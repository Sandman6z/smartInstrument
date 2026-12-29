"""连接层单元测试：局域网网段发现、端口探测、*IDN? 读取、去重与地址选择（无需真实仪器）"""
import os
import socket
import tempfile
import threading
import time
import unittest
from unittest import mock

PKG = os.environ.get("TEST_PKG", "solar_panel_tester")
lan = __import__(f"{PKG}.connection.lan_discovery", fromlist=["*"])
mgr_mod = __import__(f"{PKG}.connection.manager", fromlist=["*"])
ConnectionManager = mgr_mod.ConnectionManager


class FakeScpiServer:
    """本地回环上的假 SCPI Raw Socket 服务器"""

    def __init__(self, idn):
        self.idn = idn
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(8)
        self.port = self.sock.getsockname()[1]
        self._stop = False
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        self.sock.settimeout(0.2)
        while not self._stop:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                continue
            with conn:
                conn.settimeout(1)
                try:
                    if b"*IDN?" in conn.recv(64):
                        conn.sendall(f"{self.idn}\n".encode())
                except OSError:
                    pass

    def close(self):
        self._stop = True
        self.sock.close()


class FakeRM:
    """模拟 pyvisa ResourceManager：usb 为 {resource: idn 或 None(幽灵)}"""

    def __init__(self, usb):
        self.usb = usb

    def list_resources(self, query="?*::INSTR"):
        return tuple(self.usb)

    def open_resource(self, resource, open_timeout=None):
        idn = self.usb.get(resource)
        if idn is None:
            raise Exception("VI_ERROR_RSRC_NFOUND")
        dev = mock.MagicMock()
        dev.query.return_value = idn + "\n"
        return dev


class TestLanDiscovery(unittest.TestCase):
    def test_candidate_networks_auto_and_configured(self):
        nets = lan.candidate_networks(None, local_ips=["192.168.1.85", "192.168.1.100", "10.0.5.7"])
        self.assertEqual([str(n) for n in nets], ["192.168.1.0/24", "10.0.5.0/24"])
        nets = lan.candidate_networks(["192.168.50.0/24", "bad"], local_ips=["192.168.1.85"])
        self.assertEqual([str(n) for n in nets], ["192.168.50.0/24"])

    def test_iter_hosts_excludes_local_and_caps_size(self):
        nets = lan.candidate_networks(["192.168.1.0/24"])
        hosts = lan.iter_hosts(nets, exclude=["192.168.1.85"])
        self.assertEqual(len(hosts), 253)
        self.assertNotIn("192.168.1.85", hosts)
        big = lan.iter_hosts(lan.candidate_networks(["10.0.0.0/16"]))
        self.assertEqual(len(big), lan.MAX_HOSTS_PER_SUBNET)

    def test_usable_ip_filter(self):
        self.assertFalse(lan._is_usable_ipv4("127.0.0.1"))
        self.assertFalse(lan._is_usable_ipv4("169.254.26.116"))
        self.assertTrue(lan._is_usable_ipv4("192.168.1.85"))

    def test_discover_and_raw_idn(self):
        server = FakeScpiServer("Keysight Technologies,34461A,MY64015943,A.03.03")
        silent = socket.socket()  # 接受连接但不应答 *IDN?（模拟 VPN/代理伪造握手）
        silent.bind(("127.0.0.2", 0))
        silent.listen(8)
        try:
            t0 = time.perf_counter()
            found = lan.discover_scpi_hosts(
                ["127.0.0.1", "127.0.0.2"], ports=(server.port,), timeout=0.5, idn_timeout=0.5
            )
            self.assertLess(time.perf_counter() - t0, 2.0)
            self.assertEqual(list(found), ["127.0.0.1"])
            self.assertIn("34461A", found["127.0.0.1"]["idn"])
            self.assertIn("34461A", lan.query_idn_raw("127.0.0.1", port=server.port))
        finally:
            server.close()
            silent.close()


class TestConnectionManagerSelection(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp.name})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def _run_scan(self, usb, lan_hosts):
        """lan_hosts: {ip: idn}，均视为 5025+111 端口开放"""
        rm = FakeRM(usb)
        m = ConnectionManager(rm)
        with mock.patch.object(mgr_mod, "local_ipv4_addresses", return_value=["192.168.7.85"]), \
             mock.patch.object(mgr_mod, "discover_scpi_hosts",
                               side_effect=lambda hosts, **kw: {
                                   h: {"ports": [5025, 111], "idn": lan_hosts[h]}
                                   for h in hosts if h in lan_hosts}):
            return m, m.scan_devices()

    def test_any_subnet_ip_ghost_usb_and_dedup(self):
        usb = {
            "USB0::0x2EC7::0x8800::800831011776870007::0::INSTR": None,  # 幽灵
            "USB0::0x2EC7::0x8800::800831011776870010::0::INSTR": "ITECH Ltd., IT8811, 800831011776870010, 1.39",
            "USB3::0x2EC7::0x8800::800831011776870010::0::INSTR": "ITECH Ltd., IT8811, 800831011776870010, 1.39",
            "USB0::0x2A8D::0x1301::MY64015943::0::INSTR": "Keysight Technologies,34461A,MY64015943,A.03",
        }
        lan_hosts = {
            "192.168.7.23": "Keysight Technologies,34461A,MY64015943,A.03",  # 同一台 34461A 的 LAN 地址
            "192.168.7.201": "KEITHLEY INSTRUMENTS,MODEL DMM6500,04530412,1.7.17a",
            "192.168.7.50": "Rigol,DP832,DP8B1,00.01",  # 其他仪器
        }
        _, (dev_list, info, it8811, dmm, keysight) = self._run_scan(usb, lan_hosts)

        self.assertEqual(info[dmm], "TCPIP0::192.168.7.201::inst0::INSTR")
        self.assertEqual(info[keysight], "TCPIP0::192.168.7.23::inst0::INSTR")  # LAN 优先且映射正确
        self.assertTrue(info[it8811].endswith("800831011776870010::0::INSTR"))
        self.assertFalse(any("870007" in r for r in info.values()))  # 幽灵被过滤
        self.assertEqual(sum("IT8811" in d for d in dev_list), 1)  # USB0/USB3 去重
        self.assertEqual(sum("34461A" in d for d in dev_list), 1)  # LAN/USB 同序列号去重
        self.assertEqual(len(set(dev_list)), len(dev_list))

    def test_auto_connect_saves_cache_and_cached_host_is_scanned(self):
        lan_hosts = {"10.20.30.40": "KEITHLEY INSTRUMENTS,MODEL DMM6500,04530412,1.7.17a"}
        m, scan = self._run_scan({}, lan_hosts)
        self.assertIsNone(scan[3])  # 不在本机网段、也没配置/缓存 → 扫不到
        with mock.patch.object(mgr_mod.Config, "LAN_EXTRA_HOSTS", ["10.20.30.40"]):
            m, scan = self._run_scan({}, lan_hosts)
        self.assertIsNotNone(scan[3])  # 手动补充 IP 后可找到
        ctrl = mock.MagicMock()
        ctrl._connect_device.return_value = (True, "ok")
        m.auto_connect(scan, ctrl)
        self.assertIn("10.20.30.40", m._cached_lan_hosts())
        m, scan = self._run_scan({}, lan_hosts)
        self.assertIsNotNone(scan[3])  # 下次启动无需配置，缓存地址自动补扫


class TestNetworkDiagnostics(unittest.TestCase):
    def test_analyze_adapters_scenarios(self):
        diag = __import__(f"{PKG}.connection.diagnostics", fromlist=["*"])
        AdapterInfo = diag.AdapterInfo

        # 正常单个局域网
        ok_report = diag.analyze_adapters([
            AdapterInfo("以太网", "192.168.1.100", 24, kind=diag.classify_adapter("以太网", "192.168.1.100")),
            AdapterInfo("Loopback", "127.0.0.1", 8, kind=diag.classify_adapter("Loopback", "127.0.0.1")),
        ])
        self.assertEqual(ok_report.status, "ok")
        self.assertEqual(ok_report.issues, [])

        # 有线网卡退回 APIPA + VPN 虚拟网卡
        warn_report = diag.analyze_adapters([
            AdapterInfo("以太网 3", "169.254.26.116", 16, kind=diag.classify_adapter("以太网 3", "169.254.26.116")),
            AdapterInfo("et_7_eniy", "10.144.238.2", 24, kind=diag.classify_adapter("et_7_eniy", "10.144.238.2")),
            AdapterInfo("WLAN", "192.168.1.85", 24, kind=diag.classify_adapter("WLAN", "192.168.1.85")),
        ])
        self.assertEqual(warn_report.status, "warning")
        titles = " | ".join(i.title for i in warn_report.issues)
        self.assertIn("以太网 3", titles)
        self.assertIn("VPN", titles)

        # 完全没有可用 LAN IP
        err_report = diag.analyze_adapters([
            AdapterInfo("以太网 3", "169.254.26.116", 16, kind=diag.classify_adapter("以太网 3", "169.254.26.116")),
        ])
        self.assertEqual(err_report.status, "error")

        # 双网卡同网段
        dup_report = diag.analyze_adapters([
            AdapterInfo("以太网", "192.168.1.100", 24, kind="lan"),
            AdapterInfo("WLAN", "192.168.1.85", 24, kind="lan"),
        ])
        self.assertEqual(dup_report.status, "warning")
        self.assertTrue(any("同一网段" in i.title for i in dup_report.issues))


if __name__ == "__main__":
    unittest.main()
