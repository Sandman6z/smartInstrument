"""设备连接管理模块"""
from .manager import ConnectionManager
from .models import DeviceEntry, ScanResult, ConnectResult
from .diagnostics import AdapterInfo, NetworkIssue, NetworkReport, check_local_network

__all__ = [
    'ConnectionManager',
    'DeviceEntry',
    'ScanResult',
    'ConnectResult',
    'AdapterInfo',
    'NetworkIssue',
    'NetworkReport',
    'check_local_network',
]
