"""局域网 LXI 仪器自动发现。

不依赖仪器的固定 IP：自动识别本机所在网段（默认按 /24），并发探测
SCPI Raw Socket (5025) 与 VXI-11 Portmapper (111) 端口，只对端口开放的主机读取 *IDN?。
全部使用标准库，探测一个 /24 网段约 0.5~1 s。
"""
import asyncio
import ipaddress
import logging
import socket
from typing import Dict, Iterable, List, Optional, Sequence

SCPI_RAW_PORT = 5025
VXI11_PORTMAP_PORT = 111
DEFAULT_PORTS = (SCPI_RAW_PORT, VXI11_PORTMAP_PORT)
MAX_HOSTS_PER_SUBNET = 1024  # 防止误配大网段（如 /16）导致扫描过久


def _is_usable_ipv4(ip: str) -> bool:
    try:
        addr = ipaddress.IPv4Address(ip)
    except ValueError:
        return False
    return not (addr.is_loopback or addr.is_link_local or addr.is_unspecified or addr.is_multicast)


def local_ipv4_addresses() -> List[str]:
    """返回本机可用的 IPv4 地址（排除 127.x、169.254.x 等）。"""
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    # 默认路由出口地址（UDP connect 不会真正发包）
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ips.add(s.getsockname()[0])
    except OSError:
        pass
    return sorted(ip for ip in ips if _is_usable_ipv4(ip))


def candidate_networks(configured: Optional[Sequence[str]] = None,
                       local_ips: Optional[Sequence[str]] = None) -> List[ipaddress.IPv4Network]:
    """确定要扫描的网段：优先使用配置的 CIDR，否则按本机每个 IP 推导 /24 网段。"""
    nets = []
    if configured:
        for cidr in configured:
            try:
                nets.append(ipaddress.IPv4Network(cidr, strict=False))
            except ValueError:
                logging.warning(f"忽略无效网段配置: {cidr}")
    else:
        for ip in (local_ips if local_ips is not None else local_ipv4_addresses()):
            nets.append(ipaddress.IPv4Network(f"{ip}/24", strict=False))
    return list(dict.fromkeys(nets))


def iter_hosts(networks: Iterable[ipaddress.IPv4Network], exclude: Iterable[str] = ()) -> List[str]:
    excluded = set(exclude)
    hosts = []
    for net in networks:
        for i, host in enumerate(net.hosts()):
            if i >= MAX_HOSTS_PER_SUBNET:
                logging.warning(f"网段 {net} 过大，仅扫描前 {MAX_HOSTS_PER_SUBNET} 个地址")
                break
            h = str(host)
            if h not in excluded:
                hosts.append(h)
    return list(dict.fromkeys(hosts))


async def _port_open(host: str, port: int, timeout: float) -> bool:
    try:
        _, writer = await asyncio.wait_for(asyncio.open_connection(host, port), timeout)
    except (OSError, asyncio.TimeoutError):
        return False
    await _close(writer)
    return True


async def _close(writer):
    writer.close()
    try:
        await writer.wait_closed()
    except OSError:
        pass


async def _query_idn(host: str, port: int, timeout: float) -> Optional[str]:
    """异步读取 *IDN?，整体受 timeout 限制（VPN/代理伪造握手的主机会在超时后被丢弃）。"""
    async def _do():
        reader, writer = await asyncio.open_connection(host, port)
        try:
            writer.write(b"*IDN?\n")
            await writer.drain()
            data = await reader.readline()
        finally:
            await _close(writer)
        return data.decode("ascii", errors="ignore").strip() or None

    try:
        return await asyncio.wait_for(_do(), timeout)
    except (OSError, asyncio.TimeoutError, ValueError):
        return None


async def _discover(hosts: List[str], ports: Sequence[int], timeout: float,
                    idn_timeout: float, concurrency: int):
    sem = asyncio.Semaphore(concurrency)

    async def check(host):
        async with sem:
            results = await asyncio.gather(*(_port_open(host, p, timeout) for p in ports))
            open_ports = [p for p, ok in zip(ports, results) if ok]
            idn = None
            raw_port = SCPI_RAW_PORT if SCPI_RAW_PORT in open_ports else next(
                (p for p in open_ports if p != VXI11_PORTMAP_PORT), None
            )
            if raw_port is not None:
                idn = await _query_idn(host, raw_port, idn_timeout)
        return host, open_ports, idn

    return await asyncio.gather(*(check(h) for h in hosts))


def discover_scpi_hosts(hosts: Iterable[str], ports: Sequence[int] = DEFAULT_PORTS,
                        timeout: float = 0.5, idn_timeout: float = 1.0,
                        concurrency: int = 512) -> Dict[str, dict]:
    """并发探测端口并读取 *IDN?，只返回真正应答 *IDN? 的主机。

    返回 {host: {"ports": [开放端口], "idn": "*IDN? 响应"}}。
    全程不使用 VISA，单个 /24 网段耗时约 timeout + idn_timeout。
    """
    hosts = list(dict.fromkeys(hosts))
    if not hosts:
        return {}
    results = asyncio.run(_discover(hosts, list(ports), timeout, idn_timeout, concurrency))
    accepted = sum(1 for _, open_ports, _ in results if open_ports)
    if accepted > 32 and accepted > len(hosts) // 4:
        logging.warning(
            f"{accepted}/{len(hosts)} 个地址都接受了 TCP 连接，网络中可能存在 VPN/代理拦截"
            f"（如 EasyTier 子网代理）；已改为以 *IDN? 应答为准"
        )
    return {h: {"ports": p, "idn": idn} for h, p, idn in results if idn}


def query_idn_raw(host: str, port: int = SCPI_RAW_PORT, timeout: float = 1.0) -> Optional[str]:
    """同步读取单个主机的 *IDN?（诊断用）。"""
    return asyncio.run(_query_idn(host, port, timeout))
