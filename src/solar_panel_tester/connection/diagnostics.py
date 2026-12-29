"""本机网络配置自检与连接诊断模块（无 GUI 依赖，便于单元测试）。"""
from dataclasses import dataclass, field
import ipaddress
import logging
import subprocess
import sys
from typing import List, Optional, Sequence

from .lan_discovery import _is_usable_ipv4

# 常见虚拟/VPN 网卡关键词（仅用于风险提示，不阻断扫描）
_VPN_KEYWORDS = ("et_", "easytier", "tailscale", "zerotier", "wireguard", "tap", "tun", "clash", "vpn", "mihomo", "wintun")
_VIRTUAL_KEYWORDS = ("vmware", "vmnet", "virtualbox", "vbox", "hyper-v", "wsl", "docker", "loopback", "bluetooth", "蓝牙", "本地连接*")


@dataclass
class AdapterInfo:
    """单个 IPv4 网卡信息"""
    alias: str
    ip: str
    prefix_length: int = 24
    origin: str = ""
    kind: str = "lan"  # "lan" | "apipa" | "vpn" | "virtual" | "loopback"

    @property
    def network(self) -> Optional[str]:
        try:
            return str(ipaddress.IPv4Network(f"{self.ip}/{self.prefix_length}", strict=False))
        except ValueError:
            return None


@dataclass
class NetworkIssue:
    """单条网络配置问题或建议"""
    level: str        # "error" | "warning" | "info"
    title: str
    detail: str
    suggestion: str = ""


@dataclass
class NetworkReport:
    """本机网络配置检查报告"""
    adapters: List[AdapterInfo] = field(default_factory=list)
    issues: List[NetworkIssue] = field(default_factory=list)

    @property
    def status(self) -> str:
        if any(i.level == "error" for i in self.issues):
            return "error"
        if any(i.level == "warning" for i in self.issues):
            return "warning"
        return "ok"

    @property
    def summary(self) -> str:
        errors = [i for i in self.issues if i.level == "error"]
        warnings = [i for i in self.issues if i.level == "warning"]
        lan_ips = [a.ip for a in self.adapters if a.kind == "lan"]
        if errors:
            return f"网络异常: {errors[0].title}"
        if warnings:
            return f"网络提示: {warnings[0].title}"
        if lan_ips:
            return f"本机网络正常 ({', '.join(lan_ips[:2])})"
        return "网络检查完成"


def classify_adapter(alias: str, ip: str) -> str:
    """判断网卡类型。"""
    low = alias.lower()
    if ip.startswith("127."):
        return "loopback"
    if ip.startswith("169.254."):
        return "apipa"
    if any(k in low for k in _VPN_KEYWORDS):
        return "vpn"
    if any(k in low for k in _VIRTUAL_KEYWORDS):
        return "virtual"
    return "lan"


def _list_adapters_windows() -> List[AdapterInfo]:
    """通过 PowerShell 读取本机 IPv4 网卡信息（仅 Windows）。"""
    cmd = [
        "powershell", "-NoProfile", "-NonInteractive", "-Command",
        "Get-NetIPAddress -AddressFamily IPv4 | "
        "Select-Object InterfaceAlias,IPAddress,PrefixLength,PrefixOrigin | "
        "ConvertTo-Json -Compress",
    ]
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=5,
            encoding="utf-8", errors="ignore", creationflags=creationflags,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return []
        import json
        raw = json.loads(proc.stdout)
        if isinstance(raw, dict):
            raw = [raw]
        adapters = []
        for item in raw:
            alias = str(item.get("InterfaceAlias") or "").strip()
            ip = str(item.get("IPAddress") or "").strip()
            prefix = int(item.get("PrefixLength") or 24)
            origin = str(item.get("PrefixOrigin") or "").strip()
            if alias and ip:
                adapters.append(AdapterInfo(
                    alias=alias, ip=ip, prefix_length=prefix,
                    origin=origin, kind=classify_adapter(alias, ip),
                ))
        return adapters
    except Exception as e:
        logging.debug(f"读取 Windows 网卡信息失败: {e}")
        return []


def analyze_adapters(adapters: Sequence[AdapterInfo]) -> NetworkReport:
    """根据网卡列表分析本机网络健康状况（纯逻辑，便于单元测试）。"""
    report = NetworkReport(adapters=list(adapters))
    lan_adapters = [a for a in adapters if a.kind == "lan" and _is_usable_ipv4(a.ip)]
    apipa_eth = [
        a for a in adapters
        if a.kind == "apipa" and any(k in a.alias.lower() for k in ("以太网", "ethernet", "lan", "eth"))
    ]
    vpn_adapters = [a for a in adapters if a.kind == "vpn"]

    # 1. 有线网卡退回 APIPA 169.254.x.x（最常见现场故障）
    for a in apipa_eth:
        report.issues.append(NetworkIssue(
            level="warning",
            title=f"有线网卡「{a.alias}」未获取到有效 IP ({a.ip})",
            detail="169.254.x.x 表示网卡未收到 DHCP 分配且未配置静态 IP，通常无法与局域网仪器通信。",
            suggestion=(
                f"若该网口接在仪器交换机上，请在管理员 PowerShell 执行：\n"
                f'New-NetIPAddress -InterfaceAlias "{a.alias}" -IPAddress 192.168.1.100 -PrefixLength 24'
            ),
        ))

    # 2. 完全没有可用的局域网 IPv4
    if not lan_adapters:
        report.issues.append(NetworkIssue(
            level="error",
            title="未检测到可用的局域网 IPv4 地址",
            detail="请确认电脑已通过网线或 Wi-Fi 连接到与仪器相同的交换机/路由器。",
            suggestion="插好网线或连接实验室 Wi-Fi 后，点击「网络自检」重新检查。",
        ))

    # 3. 检测到 VPN / 组网虚拟网卡可能干扰局域网扫描
    if vpn_adapters:
        names = ", ".join(f"{a.alias} ({a.ip})" for a in vpn_adapters)
        report.issues.append(NetworkIssue(
            level="warning",
            title=f"检测到 VPN/组网虚拟网卡: {names}",
            detail="部分组网工具（如 EasyTier）会代理或拦截 192.168.1.0/24 等常见网段，可能导致扫描变慢或路由走错。",
            suggestion="若仪器连接不稳定，建议暂停 VPN/组网工具，或确保仪器所在物理网口已配置同网段静态 IP。",
        ))

    # 4. 多个非虚拟网卡落在同一网段（可能多网卡争抢路由）
    net_map = {}
    for a in lan_adapters:
        if a.network:
            net_map.setdefault(a.network, []).append(a)
    for net, items in net_map.items():
        if len(items) > 1:
            desc = " / ".join(f"{a.alias}({a.ip})" for a in items)
            report.issues.append(NetworkIssue(
                level="warning",
                title=f"多个网卡处于同一网段 {net}",
                detail=f"检测到 {desc} 同时在 {net}，Windows 可能选错出口网卡。",
                suggestion="建议只保留连接仪器交换机的那一张网卡处于该网段。",
            ))

    return report


def check_local_network(adapters: Optional[Sequence[AdapterInfo]] = None) -> NetworkReport:
    """执行本机网络配置自检。"""
    if adapters is None:
        if sys.platform.startswith("win"):
            adapters = _list_adapters_windows()
        else:
            from .lan_discovery import local_ipv4_addresses
            adapters = [
                AdapterInfo(alias="local", ip=ip, prefix_length=24, kind="lan")
                for ip in local_ipv4_addresses()
            ]
    return analyze_adapters(adapters)
