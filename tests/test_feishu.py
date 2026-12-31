"""飞书电子表格客户端与配置单元测试。"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from solar_panel_tester.data.feishu import (
    DEFAULT_SPREADSHEET_URL,
    FeishuAPIError,
    FeishuConfig,
    FeishuSheetsClient,
    SampleBlock,
    col_index_to_letter,
    col_letter_to_index,
    load_feishu_config,
    next_sample_name_and_row,
    parse_sample_blocks,
    parse_sheet_url,
    save_feishu_config,
)


class TestFeishuHelpers(unittest.TestCase):
    def test_parse_sheet_url(self):
        token, sheet_id = parse_sheet_url(DEFAULT_SPREADSHEET_URL)
        self.assertEqual(token, "WWiJs61mehjgZOtquE4cEc51nVd")
        self.assertEqual(sheet_id, "a4CLwu")

    def test_parse_raw_token(self):
        token, sheet_id = parse_sheet_url("WWiJs61mehjgZOtquE4cEc51nVd")
        self.assertEqual(token, "WWiJs61mehjgZOtquE4cEc51nVd")
        self.assertEqual(sheet_id, "")

    def test_parse_invalid_url(self):
        with self.assertRaises(ValueError):
            parse_sheet_url("https://example.com/docs/abc")

    def test_column_letter_roundtrip(self):
        cases = [(1, "A"), (4, "D"), (26, "Z"), (27, "AA"), (52, "AZ"), (53, "BA")]
        for idx, letter in cases:
            self.assertEqual(col_index_to_letter(idx), letter)
            self.assertEqual(col_letter_to_index(letter), idx)
            self.assertEqual(col_letter_to_index(letter.lower()), idx)

    def test_config_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "feishu_config.json"
            original = FeishuConfig(
                app_id="cli_test123",
                app_secret="sec_test456",
                spreadsheet_url=DEFAULT_SPREADSHEET_URL,
                sheet_id="a4CLwu",
                sample_name="样品No.2",
                start_col="E",
                resistance_row=21,
                voltage_row=22,
                current_row=23,
                write_time=False,
                time_row=18,
            )
            save_feishu_config(original, path=cfg_path)
            loaded = load_feishu_config(path=cfg_path)
            self.assertEqual(loaded, original)

    def test_parse_sample_blocks(self):
        rows = [
            ["参数信息", ""],
            ["", ""],
            ["", ""],
            ["", ""],
            ["", ""],
            ["", ""],
            ["样品No.1", "测试时间"],
            ["", "照度 (Lux)"],
            ["", "色温 (K)"],
            ["", "电阻 (Ω)"],
            ["", "电压 (V)"],
            ["", "电流 (μA)"],
            ["", ""],
            ["", ""],
            ["", ""],
            ["", ""],
            ["", ""],
            ["样品No.2", "测试时间"],
            ["", "照度 (Lux)"],
            ["", "色温 (K)"],
            ["", "电阻 (Ω)"],
            ["", "电压 (V)"],
            ["", "电流 (μA)"],
        ]
        blocks = parse_sample_blocks(rows)
        self.assertEqual(
            blocks,
            [
                SampleBlock("样品No.1", resistance_row=10, voltage_row=11, current_row=12, time_row=7, start_row=7, end_row=12),
                SampleBlock("样品No.2", resistance_row=21, voltage_row=22, current_row=23, time_row=18, start_row=18, end_row=23),
            ],
        )

    def test_parse_sample_blocks_tracks_power_rows_and_dut(self):
        rows = [[""] * 2 for _ in range(36)]
        rows[6] = ["样品No.1", "测试时间"]
        rows[9] = ["", "电阻 (Ω)"]
        rows[10] = ["", "电压 (V)"]
        rows[11] = ["", "电流 (μA)"]
        rows[12] = ["", "功率 (μW)"]
        rows[13] = ["", "单位面积功率 (μW/cm^2)"]
        rows[18] = ["DUT2", "测试时间"]
        rows[21] = ["", "电阻 (Ω)"]
        rows[22] = ["", "电压 (V)"]
        rows[23] = ["", "电流 (μA)"]
        rows[24] = ["", "功率 (μW)"]
        rows[25] = ["", "单位面积功率 (μW/cm^2)"]
        blocks = parse_sample_blocks(rows)
        self.assertEqual(blocks[0].start_row, 7)
        self.assertEqual(blocks[0].end_row, 14)
        self.assertEqual(blocks[1].name, "DUT2")
        self.assertEqual(blocks[1].start_row, 19)
        self.assertEqual(blocks[1].end_row, 26)

    def test_next_sample_name_and_row(self):
        self.assertEqual(next_sample_name_and_row([]), ("DUT1", 7))
        existing = [
            SampleBlock("样品No.1", 10, 11, 12, time_row=7, start_row=7, end_row=14),
            SampleBlock("样品No.3", 32, 33, 34, time_row=29, start_row=29, end_row=36),
        ]
        # 36 + 5 空行 (37..41) + 1 = 42
        self.assertEqual(next_sample_name_and_row(existing, gap_rows=5), ("DUT4", 42))


class TestFeishuClient(unittest.TestCase):
    def test_write_measurements_payload_and_numeric_values(self):
        client = FeishuSheetsClient("cli_test", "sec_test")
        client._token = "fake-token"
        client._token_expire_at = 9999999999.0

        captured = {}

        def fake_request(method, url, payload=None, headers=None):
            captured["method"] = method
            captured["url"] = url
            captured["payload"] = payload
            captured["headers"] = headers
            return {"code": 0, "data": {}}

        with patch.object(client, "_request_json", side_effect=fake_request):
            client.write_measurements(
                "WWiJs61mehjgZOtquE4cEc51nVd",
                "a4CLwu",
                resistances=["7500", "5500"],
                voltages=["3.6023", "3.6023"],
                currents=["442.8656", "437.6316"],
                start_col="D",
                resistance_row=10,
                voltage_row=11,
                current_row=12,
                write_time=True,
                time_row=7,
                timestamp="2026-12-29 14:00:00",
            )

        self.assertEqual(captured["method"], "POST")
        self.assertIn("WWiJs61mehjgZOtquE4cEc51nVd/values_batch_update", captured["url"])
        self.assertEqual(captured["headers"]["Authorization"], "Bearer fake-token")

        ranges = captured["payload"]["valueRanges"]
        self.assertEqual(len(ranges), 4)
        self.assertEqual(ranges[0], {"range": "a4CLwu!D10:E10", "values": [[7500, 5500]]})
        self.assertEqual(
            ranges[1], {"range": "a4CLwu!D11:E11", "values": [[3.6023, 3.6023]]}
        )
        self.assertEqual(
            ranges[2], {"range": "a4CLwu!D12:E12", "values": [[442.8656, 437.6316]]}
        )
        self.assertEqual(
            ranges[3],
            {"range": "a4CLwu!C7:C7", "values": [["2026-12-29 14:00:00"]]},
        )

    def test_write_measurements_routes_ocv_to_col_c_and_skips_time_by_default(self):
        client = FeishuSheetsClient("cli_test", "sec_test")
        client._token = "fake-token"
        client._token_expire_at = 9999999999.0

        captured = {}

        def fake_request(method, url, payload=None, headers=None):
            captured["payload"] = payload
            return {"code": 0, "data": {}}

        with patch.object(client, "_request_json", side_effect=fake_request):
            client.write_measurements(
                "WWiJs61mehjgZOtquE4cEc51nVd",
                "a4CLwu",
                resistances=["∞", "7500", "5500"],
                voltages=["3.7929", "3.6023", "3.6023"],
                currents=["", "442.8656", "437.6316"],
                start_col="D",
                resistance_row=10,
                voltage_row=11,
                current_row=12,
            )

        ranges = captured["payload"]["valueRanges"]
        self.assertEqual(
            ranges,
            [
                {"range": "a4CLwu!C11:C11", "values": [[3.7929]]},
                {"range": "a4CLwu!D10:E10", "values": [[7500, 5500]]},
                {"range": "a4CLwu!D11:E11", "values": [[3.6023, 3.6023]]},
                {"range": "a4CLwu!D12:E12", "values": [[442.8656, 437.6316]]},
            ],
        )

    def test_write_measurements_explicit_ocv(self):
        client = FeishuSheetsClient("cli_test", "sec_test")
        client._token = "fake-token"
        client._token_expire_at = 9999999999.0

        captured = {}

        def fake_request(method, url, payload=None, headers=None):
            captured["payload"] = payload
            return {"code": 0, "data": {}}

        with patch.object(client, "_request_json", side_effect=fake_request):
            client.write_measurements(
                "tok",
                "a4CLwu",
                resistances=["7500"],
                voltages=["3.5918"],
                currents=["429.6554"],
                start_col="D",
                resistance_row=21,
                voltage_row=22,
                current_row=23,
                open_circuit_voltage="3.7534",
            )

        ranges = captured["payload"]["valueRanges"]
        self.assertEqual(
            ranges[0], {"range": "a4CLwu!C22:C22", "values": [[3.7534]]}
        )
        self.assertEqual(ranges[1], {"range": "a4CLwu!D21:D21", "values": [[7500]]})

    def test_append_sample_block_formats_sorts_and_adds_formulas(self):
        client = FeishuSheetsClient("cli_test", "sec_test")
        client._token = "fake-token"
        client._token_expire_at = 9999999999.0

        existing_blocks = [
            SampleBlock("样品No.1", 10, 11, 12, time_row=7, start_row=7, end_row=14),
            SampleBlock("样品No.2", 21, 22, 23, time_row=18, start_row=18, end_row=25),
            SampleBlock("样品No.3", 32, 33, 34, time_row=29, start_row=29, end_row=36),
        ]
        captured = {}

        def fake_request(method, url, payload=None, headers=None):
            captured["payload"] = payload
            return {"code": 0, "data": {}}

        with (
            patch.object(client, "discover_sample_blocks", return_value=existing_blocks),
            patch.object(client, "_request_json", side_effect=fake_request),
        ):
            res = client.append_sample_block(
                "tok",
                "a4CLwu",
                resistances=["100", "∞", "7500"],
                voltages=["0.51236", "3.79294", "3.60234"],
                currents=["1002.52149", "", "442.86561"],
                timestamp="2026-12-29 15:10:00",
                gap_rows=5,
            )

        self.assertEqual(res["sample_name"], "DUT4")
        self.assertEqual(res["start_row"], 42)
        self.assertEqual(res["end_row"], 49)
        self.assertEqual(res["load_count"], 2)
        self.assertTrue(res["has_ocv"])

        vr = captured["payload"]["valueRanges"]
        self.assertEqual(len(vr), 1)
        self.assertEqual(vr[0]["range"], "a4CLwu!A42:E49")
        rows = vr[0]["values"]
        self.assertEqual(rows[0], ["DUT4", "测试时间", "2026-12-29 15:10:00"])
        self.assertEqual(rows[1], ["", "照度 (Lux)", ""])
        self.assertEqual(rows[2], ["", "色温 (K)", ""])
        self.assertEqual(rows[3], ["", "电阻 (Ω)", "∞", 7500, 100])
        self.assertEqual(rows[4], ["", "电压 (V)", 3.7929, 3.6023, 0.5124])
        self.assertEqual(rows[5], ["", "电流 (μA)", "", 442.8656, 1002.5215])
        self.assertEqual(rows[6], ["", "功率 (μW)", "", "=D46*D47", "=E46*E47"])
        self.assertEqual(rows[7], ["", "单位面积功率 (μW/cm^2)", "", "=D48/$D$4", "=E48/$D$4"])

    def test_create_sheet_returns_new_sheet_info(self):
        client = FeishuSheetsClient("cli_test", "sec_test")
        client._token = "fake-token"
        client._token_expire_at = 9999999999.0

        captured = {}

        def fake_request(method, url, payload=None, headers=None):
            captured["method"] = method
            captured["url"] = url
            captured["payload"] = payload
            return {
                "code": 0,
                "data": {
                    "replies": [
                        {"addSheet": {"properties": {"sheetId": "new123", "title": "XX-强光"}}}
                    ]
                },
            }

        with patch.object(client, "_request_json", side_effect=fake_request):
            info = client.create_sheet("tok", "  XX-强光  ")

        self.assertEqual(captured["method"], "POST")
        self.assertIn("tok/sheets_batch_update", captured["url"])
        self.assertEqual(
            captured["payload"],
            {"requests": [{"addSheet": {"properties": {"title": "XX-强光"}}}]},
        )
        self.assertEqual(info, {"sheet_id": "new123", "title": "XX-强光"})

    def test_create_sheet_empty_title_raises(self):
        client = FeishuSheetsClient("cli_test", "sec_test")
        with self.assertRaises(ValueError):
            client.create_sheet("tok", "   ")

    def test_append_sample_block_empty_sheet_starts_at_dut1(self):
        client = FeishuSheetsClient("cli_test", "sec_test")
        client._token = "fake-token"
        client._token_expire_at = 9999999999.0

        captured = {}

        def fake_request(method, url, payload=None, headers=None):
            captured["payload"] = payload
            return {"code": 0, "data": {}}

        with (
            patch.object(client, "discover_sample_blocks", return_value=[]),
            patch.object(client, "_request_json", side_effect=fake_request),
        ):
            res = client.append_sample_block(
                "tok",
                "new123",
                resistances=["∞", "7500"],
                voltages=["3.79", "3.60"],
                currents=["", "442.86"],
                timestamp="2026-12-31 11:25:00",
            )

        self.assertEqual(res["sample_name"], "DUT1")
        self.assertEqual(res["start_row"], 7)
        self.assertEqual(res["end_row"], 14)
        self.assertEqual(captured["payload"]["valueRanges"][0]["range"], "new123!A7:D14")
        self.assertEqual(
            captured["payload"]["valueRanges"][0]["values"][0],
            ["DUT1", "测试时间", "2026-12-31 11:25:00"],
        )

    def test_write_measurements_empty_raises(self):
        client = FeishuSheetsClient("cli_test", "sec_test")
        with self.assertRaises(ValueError):
            client.write_measurements("tok", "a4CLwu", [], [], [])

    def test_missing_credentials_raises(self):
        client = FeishuSheetsClient("", "")
        with self.assertRaises(FeishuAPIError):
            client.get_tenant_access_token()


if __name__ == "__main__":
    unittest.main()
