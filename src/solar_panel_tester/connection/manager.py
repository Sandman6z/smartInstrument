"""设备连接管理器 - 负责扫描、识别、去重、自动连接"""
import json
import logging
import os
import threading
import concurrent.futures
from pathlib import Path

from .lan_discovery import (
    VXI11_PORTMAP_PORT,
    SCPI_RAW_PORT,
    candidate_networks,
    discover_scpi_hosts,
    iter_hosts,
    local_ipv4_addresses,
)
from .models import DeviceEntry
from ..config import Config


class ConnectionManager:
    """设备连接管理器

    扫描策略（不依赖固定 IP）：
    1. USB：只枚举 USB?*INSTR 资源，打不开的幽灵/缓存设备直接丢弃；
    2. LAN：自动识别本机所在网段并发探测 5025/111 端口，只对开放端口的主机读 *IDN?；
       不再打开 VISA 缓存里的 TCPIP / .local / hislip 条目（这些是启动慢的主因）；
    3. 按 (设备类型, 序列号) 分组后再选最优地址，避免先到先得导致选错。
    """

    # 设备识别规则：*IDN? 关键字 + USB VID::PID（无 IDN 响应时兜底）
    DEVICE_CONFIGS = {
        'it8811': {
            'keywords': ['IT8811'],
            'display_name': 'ITECH IT8811',
            'usb_ids': [Config.IT8811_USB_ID],
        },
        'dmm6500': {
            'keywords': ['DMM6500'],
            'display_name': 'KEITHLEY DMM6500',
            'usb_ids': ['0x05E6::0x6500'],
        },
        'keysight_34461a': {
            'keywords': ['34461A'],
            'display_name': 'KEYSIGHT 34461A',
            'usb_ids': ['0x2A8D::0x1301'],
        },
    }

    # 同一台设备有多个地址时的连接方式优先级（数值越大越优先）
    CONNECTION_PRIORITY = {'LAN': 1, 'USB': 0}

    def __init__(self, resource_manager):
        self.rm = resource_manager
        self._scan_lock = threading.Lock()

    # ── 识别工具 ──

    def _match_key_by_idn(self, idn):
        for key, config in self.DEVICE_CONFIGS.items():
            if any(kw in idn for kw in config['keywords']):
                return key
        return None

    def _match_key_by_usb(self, resource):
        upper = resource.upper()
        for key, config in self.DEVICE_CONFIGS.items():
            for usb_id in config['usb_ids']:
                vid, pid = usb_id.upper().split("::")
                if f"::{vid}::{pid}::" in upper:
                    return key
        return None

    @staticmethod
    def _parse_idn(idn):
        parts = [p.strip() for p in idn.split(',')]
        manufacturer = parts[0] if len(parts) > 0 else ""
        model = parts[1] if len(parts) > 1 else idn
        serial = parts[2] if len(parts) > 2 else ""
        return manufacturer, model, serial

    @staticmethod
    def _usb_serial_from_resource(resource):
        # USB0::0x2EC7::0x8800::800831011776870010::0::INSTR
        parts = resource.split("::")
        return parts[3] if len(parts) > 3 else ""

    def _get_idn(self, resource):
        """通过 VISA 读取 *IDN?。

        返回 (opened, idn)：opened=False 表示资源打不开（幽灵/离线），应直接过滤。
        """
        dev = None
        try:
            dev = self.rm.open_resource(resource, open_timeout=Config.SCAN_IDN_TIMEOUT_MS)
            dev.timeout = Config.SCAN_IDN_TIMEOUT_MS
        except Exception as e:
            logging.debug(f"资源无法打开（幽灵或离线设备），跳过 {resource}: {e}")
            return False, None
        try:
            return True, dev.query("*IDN?").strip() or None
        except Exception:
            return True, None
        finally:
            try:
                dev.close()
            except Exception:
                pass

    def _make_entry(self, key, resource, connection_type, address, idn):
        if idn:
            manufacturer, model, serial = self._parse_idn(idn)
        else:
            manufacturer, model, serial = "", "", ""
        if not serial and connection_type == "USB":
            serial = self._usb_serial_from_resource(resource)

        if key:
            name = f"{manufacturer} {model}".strip() if idn else self.DEVICE_CONFIGS[key]['display_name']
        else:
            name = f"{manufacturer} {model}".strip() or "Unknown Device"
        display = f"{name} ({connection_type}: {address})"
        return DeviceEntry(
            device_key=key or "unknown", display_name=display, resource=resource,
            connection_type=connection_type, serial_number=serial,
            idn_response=idn or "", manufacturer=manufacturer, model=model,
        )

    # ── USB 探测 ──

    def _list_usb_resources(self):
        try:
            return list(self.rm.list_resources("USB?*INSTR"))
        except Exception as e:
            logging.debug(f"枚举 USB 资源失败: {e}")
            return []

    def _probe_usb(self, resource):
        opened, idn = self._get_idn(resource)
        if not opened:
            logging.info(f"  跳过离线/幽灵设备: {resource}")
            return None
        key = self._match_key_by_idn(idn) if idn else None
        key = key or self._match_key_by_usb(resource)
        if not key and not idn:
            return None
        return self._make_entry(key, resource, "USB", self._usb_serial_from_resource(resource) or resource.split("::")[0], idn)

    # ── LAN 探测 ──

    def _lan_hosts(self):
        local_ips = local_ipv4_addresses()
        networks = candidate_networks(Config.LAN_SUBNETS, local_ips)
        hosts = self._cached_lan_hosts() + list(Config.LAN_EXTRA_HOSTS)
        hosts += iter_hosts(networks, exclude=local_ips)
        logging.info(
            f"局域网扫描网段: {', '.join(str(n) for n in networks) or '无'}"
            f"（本机 IP: {', '.join(local_ips) or '无'}）"
        )
        return list(dict.fromkeys(hosts))

    def _discover_lan(self):
        """异步端口探测 + *IDN?（全程不经过 VISA），返回识别到的 LAN 设备条目"""
        hosts = self._lan_hosts()
        found = discover_scpi_hosts(
            hosts,
            timeout=Config.LAN_PORT_TIMEOUT_S,
            idn_timeout=Config.SCAN_IDN_TIMEOUT_MS / 1000,
            concurrency=Config.LAN_SCAN_CONCURRENCY,
        )
        logging.info(f"局域网扫描完成：{len(hosts)} 个地址中 {len(found)} 台仪器应答 *IDN?")
        entries = []
        for host, info in found.items():
            if VXI11_PORTMAP_PORT in info["ports"]:
                resource = f"TCPIP0::{host}::inst0::INSTR"
            else:
                resource = f"TCPIP0::{host}::{SCPI_RAW_PORT}::SOCKET"
            idn = info["idn"]
            entries.append(self._make_entry(self._match_key_by_idn(idn), resource, "LAN", host, idn))
        return entries

    # ── 上次连接缓存（仅用于补充不在自动网段内的地址） ──

    @staticmethod
    def _cache_path():
        base = os.environ.get("LOCALAPPDATA") or str(Path.home())
        return Path(base) / Config.APP_ID / "last_devices.json"

    def _cached_lan_hosts(self):
        try:
            data = json.loads(self._cache_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        hosts = []
        for resource in data.values():
            parts = str(resource).split("::")
            if len(parts) > 1 and parts[0].upper().startswith("TCPIP"):
                hosts.append(parts[1])
        return hosts

    def _save_cache(self, connected):
        if not connected:
            return
        path = self._cache_path()
        try:
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = {}
            data.update(connected)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError as e:
            logging.debug(f"保存设备缓存失败: {e}")

    # ── 扫描主流程 ──

    def _entry_score(self, entry):
        return (1 if entry.idn_response else 0, self.CONNECTION_PRIORITY.get(entry.connection_type, 0))

    def _select(self, entries):
        """按 (设备类型, 序列号) 分组选最优地址，再为每种设备选出默认项。"""
        groups = {}
        for e in entries:
            ident = e.serial_number or e.resource
            groups.setdefault((e.device_key, ident), []).append(e)

        unique = []
        for items in groups.values():
            best = max(items, key=self._entry_score)
            for other in items:
                if other is not best:
                    logging.info(f"  去重: {other.resource} 与 {best.resource} 为同一台设备，保留后者")
            unique.append(best)

        unique.sort(key=lambda e: (e.device_key, e.resource))
        seen_names = set()
        for e in unique:  # 保证下拉框显示名唯一，显示名 → 资源一一对应
            if e.display_name in seen_names:
                e.display_name = f"{e.display_name} [{e.resource}]"
            seen_names.add(e.display_name)
        chosen = {}
        for key in self.DEVICE_CONFIGS:
            candidates = [e for e in unique if e.device_key == key]
            if candidates:
                chosen[key] = max(candidates, key=self._entry_score)
        return unique, chosen

    def scan_devices(self, on_device_found=None):
        """扫描 USB 与局域网仪器。

        返回 (device_list, device_info, it8811_dev, dmm6500_dev, keysight_dev)
        """
        if not self._scan_lock.acquire(blocking=False):
            logging.warning("扫描正在进行中，跳过重复请求")
            return [], {}, None, None, None

        try:
            entries = []
            with concurrent.futures.ThreadPoolExecutor(max_workers=16) as executor:
                usb_resources = self._list_usb_resources()
                for r in usb_resources:
                    logging.info(f"扫描 USB 设备: {r}")
                lan_future = executor.submit(self._discover_lan)
                pending = {executor.submit(self._probe_usb, r) for r in usb_resources}
                pending.add(lan_future)

                while pending:
                    done, pending = concurrent.futures.wait(
                        pending, return_when=concurrent.futures.FIRST_COMPLETED
                    )
                    for fut in done:
                        try:
                            result = fut.result()
                        except Exception as e:
                            logging.error(f"扫描任务异常: {e}")
                            continue
                        for entry in (result if fut is lan_future else [result]):
                            if entry is None:
                                continue
                            entries.append(entry)
                            logging.info(f"  识别为 {entry.device_key} ({entry.connection_type}, "
                                         f"SN: {entry.serial_number or 'N/A'}): {entry.resource}")
                            if on_device_found and entry.device_key != "unknown":
                                on_device_found(entry.display_name, entry.resource, entry.device_key)

            unique, chosen = self._select(entries)
            device_list = [e.display_name for e in unique]
            device_info = {e.display_name: e.resource for e in unique}
            for key, e in chosen.items():
                logging.info(f"最终选择 {key}: {e.display_name}")

            def pick(key):
                return chosen[key].display_name if key in chosen else None

            return device_list, device_info, pick('it8811'), pick('dmm6500'), pick('keysight_34461a')

        except Exception as e:
            logging.error(f"扫描设备失败: {str(e)}")
            return [], {}, None, None, None
        finally:
            self._scan_lock.release()

    def auto_connect(self, scan_result, device_controller, on_connect=None):
        """自动连接所有已识别设备，成功的地址写入缓存。

        Args:
            scan_result: scan_devices 返回的完整元组
            device_controller: DeviceController 实例
            on_connect: 回调函数 (device_key, success, message)
        """
        _, device_info, it8811_dev, dmm_dev, keysight_dev = scan_result
        results = []
        connected = {}

        def record(key, resource, success, msg):
            results.append((key, success, msg))
            if success:
                connected[key] = resource
            if on_connect:
                on_connect(key, success, msg)

        # Step 1: LAN/独立设备可并发连接（DMM6500 + Keysight）
        lan_tasks = []
        if dmm_dev:
            lan_tasks.append(('dmm6500', device_info.get(dmm_dev, dmm_dev)))
        if keysight_dev:
            lan_tasks.append(('keysight_34461a', device_info.get(keysight_dev, keysight_dev)))

        if lan_tasks:
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as lan_executor:
                lan_futures = {
                    lan_executor.submit(device_controller._connect_device, key, resource): (key, resource)
                    for key, resource in lan_tasks
                }
                for future in concurrent.futures.as_completed(lan_futures):
                    key, resource = lan_futures[future]
                    try:
                        success, msg = future.result()
                    except Exception as e:
                        success, msg = False, str(e)
                    record(key, resource, success, msg)

        # Step 2: IT8811 单独连接（消除 USB VISA 冲突）
        if it8811_dev:
            resource = device_info.get(it8811_dev, it8811_dev)
            try:
                success, msg = device_controller._connect_device('it8811', resource)
            except Exception as e:
                success, msg = False, str(e)
            record('it8811', resource, success, msg)

        self._save_cache(connected)
        return results
