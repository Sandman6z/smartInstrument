"""设备连接管理器 - 负责扫描、识别、去重、自动连接"""
import logging
import time
import threading
import concurrent.futures
from .models import DeviceEntry
from ..config import Config


class ConnectionManager:
    """设备连接管理器

    职责：
    1. 扫描 VISA 资源并识别设备
    2. 序列号去重，过滤幽灵设备
    3. 按策略顺序/并发连接设备
    """

    # VISA 资源识别与探测规则；不依赖具体驱动类。
    DEVICE_CONFIGS = {
        'it8811': {
            'keywords': ['IT8811'],
            'display_name': 'ITECH IT8811',
            'usb_id_check': lambda r: (
                Config.IT8811_USB_ID.split("::")[0] in r
                and Config.IT8811_USB_ID.split("::")[1] in r
            ),
            'probe_targets': [],
        },
        'dmm6500': {
            'keywords': ['DMM6500'],
            'display_name': 'KEITHLEY DMM6500',
            'lan_ip_check': lambda r: Config.DMM6500_IP in r,
            'probe_targets': [f"TCPIP0::{Config.DMM6500_IP}::inst0::INSTR"],
        },
        'keysight_34461a': {
            'keywords': ['34461A'],
            'display_name': 'KEYSIGHT 34461A',
            'lan_ip_check': lambda r: Config.KEYSIGHT_IP in r,
            'probe_targets': [
                f"TCPIP0::{Config.KEYSIGHT_IP}::inst0::INSTR",
                f"TCPIP0::{Config.KEYSIGHT_HOSTNAME}::inst0::INSTR",
                f"TCPIP0::{Config.KEYSIGHT_HOSTNAME}::hislip0::INSTR",
            ],
        },
    }

    def __init__(self, resource_manager):
        self.rm = resource_manager
        self._scan_lock = threading.Lock()

    def _get_idn(self, resource):
        """获取设备的 *IDN? 响应。

        返回 (opened: bool, idn: Optional[str])：
        - opened=False 表示 open_resource 失败（例如已拔出的幽灵/缓存设备 VI_ERROR_RSRC_NFOUND），应直接过滤；
        - opened=True 但 idn=None 表示设备在线但 *IDN? 无响应。
        """
        dev = None
        try:
            dev = self.rm.open_resource(resource, open_timeout=2000)
            dev.timeout = Config.CONNECTION_TIMEOUT
        except Exception as e:
            logging.debug(f"资源无法打开（幽灵或离线设备），跳过 {resource}: {e}")
            return False, None

        try:
            idn = None
            for _ in range(3):
                try:
                    idn = dev.query("*IDN?").strip()
                    break
                except Exception:
                    time.sleep(0.3)
            return True, idn
        except Exception:
            return True, None
        finally:
            if dev:
                try:
                    dev.close()
                except Exception:
                    pass

    def _probe_device(self, resource, keywords):
        """探测指定地址是否为已知设备，匹配成功时返回完整 *IDN? 字符串，否则返回 None。"""
        dev = None
        try:
            dev = self.rm.open_resource(resource, open_timeout=2000)
            dev.timeout = 2000
            idn = dev.query("*IDN?").strip()
            return idn if any(kw in idn for kw in keywords) else None
        except Exception:
            return None
        finally:
            if dev:
                try:
                    dev.close()
                except Exception:
                    pass

    def scan_devices(self, on_device_found=None):
        """扫描 VISA 设备，序列号去重，返回结果。

        返回格式与原始 DeviceController.scan_devices 兼容：
        (device_list, device_info, it8811_dev, dmm6500_dev, keysight_dev)
        """
        if not self._scan_lock.acquire(blocking=False):
            logging.warning("扫描正在进行中，跳过重复请求")
            return [], {}, None, None, None

        try:
            resources = self.rm.list_resources()
            device_list = []
            device_info = {}
            identified_devices = {k: {'LAN': None, 'USB': None} for k in self.DEVICE_CONFIGS}
            device_entries = []

            def process_resource(resource):
                if resource.startswith("ASRL"):
                    return None

                logging.info(f"扫描设备: {resource}")
                opened, idn = self._get_idn(resource)
                if not opened:
                    logging.info(f"  跳过离线/幽灵设备: {resource}")
                    return None

                connection_type = "LAN" if "TCPIP" in resource else "USB"

                if not idn:
                    # 无 IDN 响应时，尝试用 USB ID / LAN IP 匹配
                    for key, config in self.DEVICE_CONFIGS.items():
                        if connection_type == "USB" and config.get('usb_id_check') and config['usb_id_check'](resource):
                            display_text = f"{config['display_name']} ({connection_type}: {resource.split('::')[0]})"
                            return DeviceEntry(
                                device_key=key, display_name=display_text,
                                resource=resource, connection_type=connection_type,
                                serial_number="", idn_response=""
                            ), key, display_text
                        if connection_type == "LAN" and config.get('lan_ip_check') and config['lan_ip_check'](resource):
                            display_text = f"{config['display_name']} ({connection_type}: {resource.split('::')[0]})"
                            return DeviceEntry(
                                device_key=key, display_name=display_text,
                                resource=resource, connection_type=connection_type,
                                serial_number="", idn_response=""
                            ), key, display_text
                    return None

                # 有 IDN 响应，解析
                parts = idn.split(',')
                manufacturer = parts[0].strip() if len(parts) > 0 else ""
                model = parts[1].strip() if len(parts) > 1 else idn
                serial = parts[2].strip() if len(parts) > 2 else ""

                matched_key = None
                for key, config in self.DEVICE_CONFIGS.items():
                    if any(kw in model or kw in idn for kw in config['keywords']):
                        matched_key = key
                        break

                if not matched_key:
                    display_text = f"Unknown Device ({connection_type}: {resource.split('::')[0]})"
                    return DeviceEntry(
                        device_key="unknown", display_name=display_text,
                        resource=resource, connection_type=connection_type,
                        serial_number=serial, idn_response=idn,
                        manufacturer=manufacturer, model=model
                    ), None, display_text

                config = self.DEVICE_CONFIGS[matched_key]
                display_text = f"{manufacturer} {model} ({connection_type}: {resource.split('::')[0]})"
                return DeviceEntry(
                    device_key=matched_key, display_name=display_text,
                    resource=resource, connection_type=connection_type,
                    serial_number=serial, idn_response=idn,
                    manufacturer=manufacturer, model=model
                ), matched_key, display_text

            # 线程池并发探测
            with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
                scan_futures = [executor.submit(process_resource, res) for res in resources]

                # 主动探测任务
                for key, config in self.DEVICE_CONFIGS.items():
                    for target_addr in config.get('probe_targets', []):
                        if target_addr in resources:
                            continue
                        def make_probe(k, conf, addr):
                            idn = self._probe_device(addr, conf['keywords'])
                            if idn:
                                parts = idn.split(',')
                                manufacturer = parts[0].strip() if len(parts) > 0 else ""
                                model = parts[1].strip() if len(parts) > 1 else ""
                                serial = parts[2].strip() if len(parts) > 2 else ""
                                entry = DeviceEntry(
                                    device_key=k,
                                    display_name=f"{conf['display_name']} (LAN: {addr.split('::')[1]})",
                                    resource=addr, connection_type="LAN",
                                    serial_number=serial, idn_response=idn,
                                    manufacturer=manufacturer, model=model,
                                )
                                return entry, k, entry.display_name
                            return None
                        scan_futures.append(
                            executor.submit(make_probe, key, config, target_addr)
                        )

                for future in concurrent.futures.as_completed(scan_futures):
                    try:
                        result = future.result()
                        if result is None:
                            continue
                        entry, matched_key, display_text = result

                        # 序列号去重：相同 device_key + serial_number → 只保留第一个
                        is_dup = False
                        for existing in device_entries:
                            if (existing.device_key == entry.device_key
                                    and existing.serial_number
                                    and existing.serial_number == entry.serial_number):
                                is_dup = True
                                logging.info(f"  去重: {entry.resource} 与 {existing.resource} 序列号相同，跳过")
                                break
                        if is_dup:
                            continue

                        device_entries.append(entry)

                        if display_text not in device_list:
                            device_list.append(display_text)
                            device_info[display_text] = entry.resource

                        if matched_key:
                            logging.info(f"  识别为 {matched_key} ({entry.connection_type}, SN: {entry.serial_number or 'N/A'})")
                            existing_entry = identified_devices[matched_key][entry.connection_type]

                            def _entry_score(e):
                                # 优先级：有 IDN 响应 > 直连固定 IP（非 .local / hislip）> 其他
                                is_direct_ip = (
                                    e.connection_type == "LAN"
                                    and ".local" not in e.resource.lower()
                                    and "hislip" not in e.resource.lower()
                                )
                                return (1 if e.idn_response else 0, 1 if is_direct_ip else 0)

                            if existing_entry is None or _entry_score(entry) > _entry_score(existing_entry):
                                identified_devices[matched_key][entry.connection_type] = entry
                        else:
                            logging.info(f"  未匹配已知设备: {display_text}")

                        if on_device_found:
                            on_device_found(display_text, entry.resource, matched_key)

                    except Exception as e:
                        logging.error(f"扫描任务异常: {e}")

            # 最终选择（优先 LAN，其次有 IDN 的 USB）
            def _pick_display(key):
                lan = identified_devices[key]['LAN']
                usb = identified_devices[key]['USB']
                chosen = lan or usb
                return chosen.display_name if chosen else None

            it8811_dev = _pick_display('it8811')
            dmm_dev = _pick_display('dmm6500')
            keysight_dev = _pick_display('keysight_34461a')

            for key in self.DEVICE_CONFIGS:
                dev = _pick_display(key)
                if dev:
                    logging.info(f"最终选择 {key}: {dev}")

            return device_list, device_info, it8811_dev, dmm_dev, keysight_dev

        except Exception as e:
            logging.error(f"扫描设备失败: {str(e)}")
            return [], {}, None, None, None
        finally:
            self._scan_lock.release()

    def auto_connect(self, scan_result, device_controller, on_connect=None):
        """自动连接所有已识别设备。

        Args:
            scan_result: scan_devices 返回的完整元组
            device_controller: DeviceController 实例
            on_connect: 回调函数 (device_key, success, message)
        """
        _, device_info, it8811_dev, dmm_dev, keysight_dev = scan_result
        results = []

        # Step 1: LAN 设备可并发连接（DMM6500 + Keysight）
        lan_tasks = []
        if dmm_dev:
            resource = device_info.get(dmm_dev, dmm_dev)
            lan_tasks.append(('dmm6500', resource))
        if keysight_dev:
            resource = device_info.get(keysight_dev, keysight_dev)
            lan_tasks.append(('keysight_34461a', resource))

        if lan_tasks:
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as lan_executor:
                lan_futures = {}
                for key, resource in lan_tasks:
                    fut = lan_executor.submit(device_controller._connect_device, key, resource)
                    lan_futures[fut] = key

                for future in concurrent.futures.as_completed(lan_futures):
                    key = lan_futures[future]
                    try:
                        success, msg = future.result()
                        results.append((key, success, msg))
                        if on_connect:
                            on_connect(key, success, msg)
                    except Exception as e:
                        results.append((key, False, str(e)))
                        if on_connect:
                            on_connect(key, False, str(e))

        # Step 2: USB 设备顺序连接（IT8811 单独连接，消除 VISA 冲突）
        if it8811_dev:
            resource = device_info.get(it8811_dev, it8811_dev)
            try:
                success, msg = device_controller._connect_device('it8811', resource)
                results.append(('it8811', success, msg))
                if on_connect:
                    on_connect('it8811', success, msg)
            except Exception as e:
                results.append(('it8811', False, str(e)))
                if on_connect:
                    on_connect('it8811', False, str(e))

        return results
