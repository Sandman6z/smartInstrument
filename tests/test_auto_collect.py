"""全自动采集 ΔV 触发规则单元测试。"""
import unittest

from solar_panel_tester.data.manager import is_ocv_stabilized, should_record_auto_point


class TestAutoCollectRule(unittest.TestCase):
    def test_first_point_always_recorded(self):
        self.assertTrue(should_record_auto_point(3.6023, None, delta_v=0.10))

    def test_small_drop_skipped(self):
        self.assertFalse(should_record_auto_point(3.55, 3.60, delta_v=0.10))
        self.assertFalse(should_record_auto_point(3.505, 3.60, delta_v=0.10))

    def test_drop_reaching_threshold_recorded(self):
        self.assertTrue(should_record_auto_point(3.50, 3.60, delta_v=0.10))
        self.assertTrue(should_record_auto_point(3.4128, 3.6023, delta_v=0.10))

    def test_upward_noise_spike_ignored(self):
        self.assertFalse(should_record_auto_point(3.75, 3.60, delta_v=0.10))

    def test_last_point_always_recorded(self):
        self.assertTrue(should_record_auto_point(3.59, 3.60, delta_v=0.10, is_last=True))

    def test_ocv_stabilization(self):
        self.assertFalse(is_ocv_stabilized([3.79, 3.79], consecutive=3, tolerance_v=0.002))
        self.assertFalse(is_ocv_stabilized([3.75, 3.79, 3.791], consecutive=3, tolerance_v=0.002))
        self.assertTrue(is_ocv_stabilized([3.75, 3.7900, 3.7912, 3.7908], consecutive=3, tolerance_v=0.002))


if __name__ == "__main__":
    unittest.main()
