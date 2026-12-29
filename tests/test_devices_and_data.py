"""设备驱动、线程锁与数据管理器的无硬件单元测试。"""
import os
import tempfile
import threading
import unittest
from unittest.mock import patch

from solar_panel_tester.data.manager import DataManager
from solar_panel_tester.device.load import IT8811
from solar_panel_tester.device.multimeter import DMM6500, Keysight34461A


class _FakeVisaInstrument:
    def __init__(self, responses=None):
        self.timeout = 3000
        self.writes = []
        self.queries = []
        self.responses = responses or {}
        self.closed = False
        self.read_termination = None
        self.write_termination = None

    def write(self, cmd):
        self.writes.append(cmd)
        return len(cmd)

    def query(self, cmd):
        self.queries.append(cmd)
        val = self.responses.get(cmd, "OK")
        if isinstance(val, Exception):
            raise val
        return val

    def close(self):
        self.closed = True


class _FakeRM:
    def __init__(self, dev):
        self.dev = dev

    def open_resource(self, resource):
        return self.dev


class TestSolarPanelCore(unittest.TestCase):
    def test_base_socket_termination_and_connect(self):
        dev = _FakeVisaInstrument({"*IDN?": "KEITHLEY,MODEL DMM6500,04530412,1.7.17a\n"})
        dmm = DMM6500(_FakeRM(dev), "TCPIP0::192.168.1.50::5025::SOCKET")
        ok, _ = dmm.connect()
        self.assertTrue(ok)
        self.assertEqual(dev.read_termination, "\n")
        self.assertEqual(dev.write_termination, "\n")
        dmm.disconnect()
        self.assertTrue(dev.closed)

    def test_keysight_get_current(self):
        dev = _FakeVisaInstrument({
            "*IDN?": "Keysight Technologies,34461A,MY64015943,A.03",
            "MEAS:CURR:DC?": "1.250\n",
        })
        ks = Keysight34461A(_FakeRM(dev), "TCPIP0::192.168.1.51::inst0::INSTR")
        ok, _ = ks.connect()
        self.assertTrue(ok)
        self.assertEqual(ks.get_current(), (True, "1.250"))

    def test_it8811_timeout_restored_under_lock(self):
        dev = _FakeVisaInstrument({"RES?": TimeoutError("timeout")})
        load = IT8811(_FakeRM(dev), "USB0::x::INSTR", timeout=3000)
        load.instrument = dev
        ok, _ = load.get_value("CR")
        self.assertFalse(ok)
        self.assertEqual(dev.timeout, 3000)

    def test_io_lock_serializes_concurrent_calls(self):
        load = IT8811(_FakeRM(_FakeVisaInstrument()), "USB0::x::INSTR")
        dev = _FakeVisaInstrument({"RES?": "500"})
        load.instrument = dev
        errors = []

        def worker():
            try:
                for _ in range(50):
                    load.get_value("CR")
                    with patch("solar_panel_tester.device.load.time.sleep"):
                        load.toggle_output("OFF")
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=worker) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])

    def test_data_manager_record_export_utf8_bom_and_clear(self):
        dm = DataManager()
        ok, count = dm.record_data("500", "18.5", "2.1")
        self.assertTrue(ok)
        self.assertEqual(count, 1)
        dm.record_data("400", "17.2", "2.4")

        with tempfile.TemporaryDirectory() as tmp:
            old_cwd = os.getcwd()
            os.chdir(tmp)
            try:
                ok, _, filename = dm.save_to_csv()
                self.assertTrue(ok)
                with open(filename, "rb") as f:
                    raw = f.read()
                self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
                text = raw.decode("utf-8-sig")
                self.assertIn("IT8811 (电阻),500,400", text)
            finally:
                os.chdir(old_cwd)

        dm.clear_data()
        self.assertEqual(dm.column_count, 0)
        ok, _, _ = dm.save_to_csv()
        self.assertFalse(ok)


if __name__ == "__main__":
    unittest.main()
