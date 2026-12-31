"""飞书电子表格直连客户端（基于飞书开放平台 OpenAPI，仅使用 Python 标准库）。"""
from __future__ import annotations

import json
import logging
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from ..config import Config

FEISHU_API_BASE = "https://open.feishu.cn/open-apis"
DEFAULT_SPREADSHEET_URL = (
    "https://pipasfkhxr8.feishu.cn/sheets/WWiJs61mehjgZOtquE4cEc51nVd?sheet=a4CLwu"
)

_SHEET_TOKEN_RE = re.compile(r"/sheets/([A-Za-z0-9_-]+)")
_COL_RE = re.compile(r"^[A-Za-z]+$")


@dataclass
class SampleBlock:
    """从飞书子表自动识别出的单组样品数据块。"""

    name: str
    resistance_row: int
    voltage_row: int
    current_row: int
    time_row: int | None = None
    start_row: int | None = None
    end_row: int | None = None

    @property
    def summary(self) -> str:
        time_part = f"时间 R{self.time_row}、" if self.time_row else ""
        return (
            f"{time_part}电阻 R{self.resistance_row}、"
            f"电压 R{self.voltage_row}、电流 R{self.current_row}"
        )


@dataclass
class FeishuConfig:
    """本地持久化的飞书同步配置（不包含在 Git 仓库中）。"""

    app_id: str = ""
    app_secret: str = ""
    spreadsheet_url: str = DEFAULT_SPREADSHEET_URL
    sheet_id: str = "a4CLwu"
    sample_name: str = "样品No.1"
    start_col: str = "D"
    resistance_row: int = 10
    voltage_row: int = 11
    current_row: int = 12
    write_time: bool = False
    time_row: int = 7


class FeishuAPIError(RuntimeError):
    """飞书 OpenAPI 返回错误。"""

    def __init__(self, message: str, code: int | None = None):
        super().__init__(message)
        self.code = code


def get_config_path() -> Path:
    """返回本地飞书配置文件路径：%LOCALAPPDATA%\\<APP_ID>\\feishu_config.json。"""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        base_dir = Path(local_app_data) / Config.APP_ID
    else:
        base_dir = Path.home() / ".config" / Config.APP_ID
    return base_dir / "feishu_config.json"


def load_feishu_config(path: Path | None = None) -> FeishuConfig:
    """从本地 JSON 加载配置；文件不存在或损坏时返回默认配置。"""
    cfg_path = path or get_config_path()
    if not cfg_path.exists():
        return FeishuConfig()
    try:
        raw = json.loads(cfg_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return FeishuConfig()
        defaults = FeishuConfig()
        return FeishuConfig(
            app_id=str(raw.get("app_id", defaults.app_id)).strip(),
            app_secret=str(raw.get("app_secret", defaults.app_secret)).strip(),
            spreadsheet_url=str(
                raw.get("spreadsheet_url", defaults.spreadsheet_url)
            ).strip()
            or defaults.spreadsheet_url,
            sheet_id=str(raw.get("sheet_id", defaults.sheet_id)).strip(),
            sample_name=str(raw.get("sample_name", defaults.sample_name)).strip()
            or defaults.sample_name,
            start_col=str(raw.get("start_col", defaults.start_col)).strip().upper()
            or defaults.start_col,
            resistance_row=int(raw.get("resistance_row", defaults.resistance_row)),
            voltage_row=int(raw.get("voltage_row", defaults.voltage_row)),
            current_row=int(raw.get("current_row", defaults.current_row)),
            write_time=bool(raw.get("write_time", defaults.write_time)),
            time_row=int(raw.get("time_row", defaults.time_row)),
        )
    except Exception as exc:
        logging.warning("读取飞书配置失败，使用默认值: %s", exc)
        return FeishuConfig()


def save_feishu_config(config: FeishuConfig, path: Path | None = None) -> Path:
    """将飞书配置保存到本地 JSON 文件。"""
    cfg_path = path or get_config_path()
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(
        json.dumps(asdict(config), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return cfg_path


def parse_sheet_url(url_or_token: str) -> tuple[str, str]:
    """解析飞书表格链接，返回 (spreadsheet_token, sheet_id)。

    同时兼容直接传入 spreadsheet_token 的情况（此时 sheet_id 为空字符串）。
    """
    text = (url_or_token or "").strip()
    if not text:
        raise ValueError("飞书表格链接不能为空")

    if "://" not in text and "/" not in text:
        return text, ""

    parsed = urllib.parse.urlparse(text)
    match = _SHEET_TOKEN_RE.search(parsed.path)
    if not match:
        raise ValueError("无法从链接中识别表格 token（应包含 /sheets/<token>）")
    token = match.group(1)

    query = urllib.parse.parse_qs(parsed.query)
    sheet_id = (query.get("sheet") or [""])[0].strip()
    return token, sheet_id


def col_letter_to_index(col: str) -> int:
    """将 Excel 列标转换为 1 起始列号：A -> 1, Z -> 26, AA -> 27。"""
    cleaned = (col or "").strip().upper()
    if not _COL_RE.match(cleaned):
        raise ValueError(f"无效的列标: {col!r}")
    index = 0
    for ch in cleaned:
        index = index * 26 + (ord(ch) - ord("A") + 1)
    return index


def col_index_to_letter(index: int) -> str:
    """将 1 起始列号转换为 Excel 列标：1 -> A, 26 -> Z, 27 -> AA。"""
    if index < 1:
        raise ValueError(f"列号必须 >= 1，收到 {index}")
    letters: list[str] = []
    n = index
    while n > 0:
        n, rem = divmod(n - 1, 26)
        letters.append(chr(ord("A") + rem))
    return "".join(reversed(letters))


def _cell_text(cell: Any) -> str:
    """将飞书单元格值（纯文本或富文本片段列表）提取为去首尾空白的字符串。"""
    if cell is None:
        return ""
    if isinstance(cell, list):
        return "".join(
            str(seg.get("text", "")) if isinstance(seg, dict) else str(seg)
            for seg in cell
        ).strip()
    return str(cell).strip()


def parse_sample_blocks(rows_ab: list[list[Any]]) -> list[SampleBlock]:
    """从子表 A/B 列扫描所有样品数据块及其对应行号。

    约定：
    - A 列出现含「样品」/「Sample」/「DUT」的标题（如 `样品No.1`、`DUT1`）开启一个新数据块；
    - B 列匹配 `测试时间` / `电阻` / `电压` / `电流` / `功率` / `单位面积功率` 确定行号与块结束行。
    """
    blocks: list[SampleBlock] = []
    current_name: str | None = None
    block_start_row: int | None = None
    time_row: int | None = None
    res_row: int | None = None
    volt_row: int | None = None
    curr_row: int | None = None
    last_label_row: int | None = None

    def _flush():
        nonlocal current_name, block_start_row, time_row, res_row, volt_row, curr_row, last_label_row
        if current_name and res_row and volt_row and curr_row:
            end_row = max(r for r in (curr_row, last_label_row) if r is not None)
            blocks.append(
                SampleBlock(
                    name=current_name,
                    resistance_row=res_row,
                    voltage_row=volt_row,
                    current_row=curr_row,
                    time_row=time_row,
                    start_row=block_start_row or time_row or res_row,
                    end_row=end_row,
                )
            )
        current_name = None
        block_start_row = None
        time_row = None
        res_row = None
        volt_row = None
        curr_row = None
        last_label_row = None

    for row_idx, row in enumerate(rows_ab, start=1):
        a = _cell_text(row[0]) if len(row) > 0 else ""
        b = _cell_text(row[1]) if len(row) > 1 else ""
        a_lower = a.lower()

        if a and ("样品" in a or "sample" in a_lower or a_lower.startswith("dut")):
            _flush()
            current_name = a
            block_start_row = row_idx

        if not current_name:
            continue

        if "测试时间" in b and time_row is None:
            time_row = row_idx
            last_label_row = row_idx
        elif "电阻" in b and res_row is None:
            res_row = row_idx
            last_label_row = row_idx
        elif "电压" in b and volt_row is None:
            volt_row = row_idx
            last_label_row = row_idx
        elif "电流" in b and curr_row is None:
            curr_row = row_idx
            last_label_row = row_idx
        elif "单位面积功率" in b or "功率" in b:
            last_label_row = row_idx

    _flush()
    return blocks


_TRAILING_NUM_RE = re.compile(r"(\d+)\s*$")


def next_sample_name_and_row(
    blocks: list[SampleBlock],
    *,
    gap_rows: int = 5,
    default_start_row: int = 7,
) -> tuple[str, int]:
    """根据已有样品块列表计算下一个样品名称与起始行号。

    - 无历史数据块：返回 `("DUT1", default_start_row)`；
    - 有历史数据块：编号取已有最大末尾数字 + 1（无数字则按块数量 + 1），
      起始行位于最后一个块结束行之后并留空 `gap_rows` 行（默认 5 行）。
    """
    if not blocks:
        return "DUT1", default_start_row

    nums = []
    for b in blocks:
        m = _TRAILING_NUM_RE.search(b.name)
        if m:
            nums.append(int(m.group(1)))
    next_num = (max(nums) + 1) if nums else (len(blocks) + 1)

    last_end = max(
        (b.end_row if b.end_row is not None else b.current_row + 2)
        for b in blocks
    )
    return f"DUT{next_num}", last_end + gap_rows + 1


def _to_cell_value(value: Any, decimals: int | None = 4) -> int | float | str:
    """尽可能将数值字符串转换为数字（默认最多 4 位小数），便于飞书公式计算。"""
    if value is None:
        return ""
    if isinstance(value, (int, float)):
        if isinstance(value, float) and decimals is not None:
            return round(value, decimals)
        return value
    text = str(value).strip()
    if not text:
        return ""
    try:
        num = float(text)
    except ValueError:
        return text
    if num.is_integer() and ("." not in text and "e" not in text.lower()):
        return int(num)
    if decimals is not None:
        return round(num, decimals)
    return num


def _prepare_measurements(
    resistances: list[Any],
    voltages: list[Any],
    currents: list[Any],
    open_circuit_voltage: Any | None = None,
) -> tuple[Any | None, list[Any], list[Any], list[Any]]:
    """分离 OCV 与带载点，并将带载点按电阻从大到小（如 7500 -> 100）排列。"""
    ocv_tokens = {"∞", "inf", "open", "ocv", "开路"}
    ocv_value = open_circuit_voltage
    load_points: list[tuple[float | None, int, Any, Any, Any]] = []

    total_in = max(len(resistances), len(voltages), len(currents))
    for idx in range(total_in):
        r = resistances[idx] if idx < len(resistances) else ""
        v = voltages[idx] if idx < len(voltages) else ""
        c = currents[idx] if idx < len(currents) else ""
        if str(r).strip().lower() in ocv_tokens:
            if ocv_value is None and str(v).strip() != "":
                ocv_value = v
            continue
        try:
            r_num: float | None = float(str(r).strip())
        except (ValueError, TypeError):
            r_num = None
        load_points.append((r_num, idx, r, v, c))

    # 数字电阻按降序排列（7500 -> 100），非数字保持原相对顺序在后
    load_points.sort(key=lambda item: (item[0] is None, -(item[0] or 0.0), item[1]))

    load_res = [p[2] for p in load_points]
    load_volt = [p[3] for p in load_points]
    load_curr = [p[4] for p in load_points]
    return ocv_value, load_res, load_volt, load_curr


def _format_api_error(code: int | None, msg: str) -> str:
    """把常见飞书错误码翻译成可读中文提示。"""
    if code in (10003, 10014):
        return f"App ID 或 App Secret 不正确（{code}: {msg}）"
    if code in (99991663, 99991668):
        return f"凭证无效或已过期（{code}: {msg}）"
    if code in (1310213, 1310214, 91403):
        return (
            f"应用没有该表格的编辑权限（{code}: {msg}）。"
            "请在飞书表格「分享 → 管理协作者」确认已添加对应应用并设为「可编辑」。"
        )
    if code in (1310215, 90201, 90215):
        return f"未找到目标子表或表格不存在（{code}: {msg}）"
    return f"飞书接口错误（{code}: {msg}）" if code is not None else msg


class FeishuSheetsClient:
    """轻量飞书电子表格 OpenAPI 客户端（应用身份 tenant_access_token）。"""

    def __init__(self, app_id: str, app_secret: str, timeout: float = 15.0):
        self.app_id = app_id.strip()
        self.app_secret = app_secret.strip()
        self.timeout = timeout
        self._token: str = ""
        self._token_expire_at: float = 0.0

    def _request_json(
        self,
        method: str,
        url: str,
        payload: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        req_headers = {"Content-Type": "application/json; charset=utf-8"}
        if headers:
            req_headers.update(headers)
        data = (
            json.dumps(payload, ensure_ascii=False).encode("utf-8")
            if payload is not None
            else None
        )
        req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                body = resp.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(err_body)
                code = parsed.get("code")
                msg = parsed.get("msg") or err_body
                raise FeishuAPIError(_format_api_error(code, msg), code=code) from exc
            except json.JSONDecodeError:
                raise FeishuAPIError(
                    f"HTTP {exc.code}: {err_body or exc.reason}"
                ) from exc
        except urllib.error.URLError as exc:
            raise FeishuAPIError(f"无法连接飞书服务器: {exc.reason}") from exc

        try:
            result = json.loads(body)
        except json.JSONDecodeError as exc:
            raise FeishuAPIError(f"飞书返回了非 JSON 响应: {body[:200]}") from exc

        code = result.get("code")
        if code != 0:
            raise FeishuAPIError(
                _format_api_error(code, str(result.get("msg", ""))),
                code=code,
            )
        return result

    def get_tenant_access_token(self, force_refresh: bool = False) -> str:
        """获取并缓存 tenant_access_token。"""
        if not self.app_id or not self.app_secret:
            raise FeishuAPIError("请先填写 App ID 和 App Secret")

        now = time.time()
        if not force_refresh and self._token and now < self._token_expire_at:
            return self._token

        url = f"{FEISHU_API_BASE}/auth/v3/tenant_access_token/internal"
        result = self._request_json(
            "POST",
            url,
            payload={"app_id": self.app_id, "app_secret": self.app_secret},
        )
        token = result.get("tenant_access_token", "")
        if not token:
            raise FeishuAPIError("未能获取 tenant_access_token")
        expire = int(result.get("expire", 7200))
        self._token = token
        self._token_expire_at = now + max(60, expire - 120)
        return token

    def _auth_headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.get_tenant_access_token()}"}

    def list_sheets(self, spreadsheet_token: str) -> list[dict[str, Any]]:
        """获取电子表格下的全部子表信息（sheet_id, title, index）。"""
        url = (
            f"{FEISHU_API_BASE}/sheets/v3/spreadsheets/"
            f"{urllib.parse.quote(spreadsheet_token)}/sheets/query"
        )
        result = self._request_json("GET", url, headers=self._auth_headers())
        sheets = result.get("data", {}).get("sheets", [])
        return [
            {
                "sheet_id": s.get("sheet_id", ""),
                "title": s.get("title", ""),
                "index": s.get("index", 0),
            }
            for s in sheets
        ]

    def create_sheet(self, spreadsheet_token: str, title: str) -> dict[str, Any]:
        """在电子表格中新建一个子表标签页，返回 {sheet_id, title}。"""
        clean_title = (title or "").strip()
        if not clean_title:
            raise ValueError("新子表名称不能为空")
        url = (
            f"{FEISHU_API_BASE}/sheets/v2/spreadsheets/"
            f"{urllib.parse.quote(spreadsheet_token)}/sheets_batch_update"
        )
        result = self._request_json(
            "POST",
            url,
            payload={
                "requests": [
                    {"addSheet": {"properties": {"title": clean_title}}}
                ]
            },
            headers=self._auth_headers(),
        )
        replies = result.get("data", {}).get("replies") or []
        props = (replies[0].get("addSheet") or {}).get("properties") or {} if replies else {}
        sheet_id = props.get("sheetId") or props.get("sheet_id") or ""
        if not sheet_id:
            raise FeishuAPIError("新建子表成功但未返回 sheet_id")
        return {"sheet_id": sheet_id, "title": props.get("title") or clean_title}

    def read_range(
        self, spreadsheet_token: str, sheet_id: str, cell_range: str
    ) -> list[list[Any]]:
        """读取指定子表区域的值（FormattedValue）。"""
        full_range = f"{sheet_id}!{cell_range}"
        url = (
            f"{FEISHU_API_BASE}/sheets/v2/spreadsheets/"
            f"{urllib.parse.quote(spreadsheet_token)}/values/"
            f"{urllib.parse.quote(full_range)}?valueRenderOption=FormattedValue"
        )
        result = self._request_json("GET", url, headers=self._auth_headers())
        return result.get("data", {}).get("valueRange", {}).get("values", []) or []

    def discover_sample_blocks(
        self, spreadsheet_token: str, sheet_id: str, max_rows: int = 200
    ) -> list[SampleBlock]:
        """自动扫描子表 A/B 列，返回其中全部样品数据块（如 样品No.1/2/3）。"""
        rows_ab = self.read_range(spreadsheet_token, sheet_id, f"A1:B{max_rows}")
        return parse_sample_blocks(rows_ab)

    def write_measurements(
        self,
        spreadsheet_token: str,
        sheet_id: str,
        resistances: list[Any],
        voltages: list[Any],
        currents: list[Any],
        *,
        start_col: str = "D",
        resistance_row: int = 10,
        voltage_row: int = 11,
        current_row: int = 12,
        open_circuit_voltage: Any | None = None,
        write_time: bool = False,
        time_row: int = 7,
        timestamp: str | None = None,
    ) -> dict[str, Any]:
        """将测量数据批量写入飞书子表（默认不改动测试时间/照度/色温等人工字段）。

        - 若提供 `open_circuit_voltage`，或数据中存在电阻为 `∞` / `OCV` / `开路` 的点，
          则把开路电压写入目标样品块的 `C{voltage_row}`；
        - 其余带载测试点（电阻/电压/电流）从 `start_col`（默认 `D` 列）起横向写入。
        """
        if not sheet_id:
            raise ValueError("请先选择或填写目标子表 sheet_id")

        for label, row_num in (
            ("电阻行", resistance_row),
            ("电压行", voltage_row),
            ("电流行", current_row),
        ):
            if row_num < 1:
                raise ValueError(f"{label}必须 >= 1")

        ocv_value, load_res, load_volt, load_curr = _prepare_measurements(
            resistances, voltages, currents, open_circuit_voltage=open_circuit_voltage
        )

        count = len(load_res)
        if count == 0 and (ocv_value is None or str(ocv_value).strip() == ""):
            raise ValueError("没有可上传的测试数据")

        value_ranges: list[dict[str, Any]] = []

        if ocv_value is not None and str(ocv_value).strip() != "":
            value_ranges.append(
                {
                    "range": f"{sheet_id}!C{voltage_row}:C{voltage_row}",
                    "values": [[_to_cell_value(ocv_value)]],
                }
            )

        if count > 0:
            start_idx = col_letter_to_index(start_col)
            end_idx = start_idx + count - 1
            start_letter = col_index_to_letter(start_idx)
            end_letter = col_index_to_letter(end_idx)

            value_ranges.extend(
                [
                    {
                        "range": f"{sheet_id}!{start_letter}{resistance_row}:{end_letter}{resistance_row}",
                        "values": [[_to_cell_value(x) for x in load_res]],
                    },
                    {
                        "range": f"{sheet_id}!{start_letter}{voltage_row}:{end_letter}{voltage_row}",
                        "values": [[_to_cell_value(x) for x in load_volt]],
                    },
                    {
                        "range": f"{sheet_id}!{start_letter}{current_row}:{end_letter}{current_row}",
                        "values": [[_to_cell_value(x) for x in load_curr]],
                    },
                ]
            )

        if write_time and time_row >= 1:
            ts = timestamp or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            value_ranges.append(
                {
                    "range": f"{sheet_id}!C{time_row}:C{time_row}",
                    "values": [[ts]],
                }
            )

        url = (
            f"{FEISHU_API_BASE}/sheets/v2/spreadsheets/"
            f"{urllib.parse.quote(spreadsheet_token)}/values_batch_update"
        )
        return self._request_json(
            "POST",
            url,
            payload={"valueRanges": value_ranges},
            headers=self._auth_headers(),
        )

    def append_sample_block(
        self,
        spreadsheet_token: str,
        sheet_id: str,
        resistances: list[Any],
        voltages: list[Any],
        currents: list[Any],
        *,
        open_circuit_voltage: Any | None = None,
        timestamp: str | None = None,
        gap_rows: int = 5,
        default_start_row: int = 7,
        start_col: str = "D",
        area_cell: str = "$D$4",
        max_scan_rows: int = 500,
    ) -> dict[str, Any]:
        """在子表末尾追加一组新的样品数据块（不覆盖历史数据）。

        - 若无历史数据块：命名 `DUT1`，从 `default_start_row`（默认第 7 行）写入；
        - 若有历史数据块：编号在已有最大编号基础上 +1，与上一个块之间留空 `gap_rows`（默认 5）行；
        - 所有数值四舍五入保留最多 4 位小数，带载点按电阻从大到小（7500 -> 100）排列；
        - 自动写入 `功率 (μW)` 公式 `=<col>{v}*<col>{i}` 与 `单位面积功率 (μW/cm^2)` 公式 `=<col>{p}/{area_cell}`。
        """
        if not sheet_id:
            raise ValueError("请先选择或填写目标子表 sheet_id")

        ocv_value, load_res, load_volt, load_curr = _prepare_measurements(
            resistances, voltages, currents, open_circuit_voltage=open_circuit_voltage
        )
        count = len(load_res)
        has_ocv = ocv_value is not None and str(ocv_value).strip() != ""
        if count == 0 and not has_ocv:
            raise ValueError("没有可上传的测试数据")

        blocks = self.discover_sample_blocks(
            spreadsheet_token, sheet_id, max_rows=max_scan_rows
        )
        sample_name, start_row = next_sample_name_and_row(
            blocks, gap_rows=gap_rows, default_start_row=default_start_row
        )
        end_row = start_row + 7

        time_row = start_row
        res_row = start_row + 3
        volt_row = start_row + 4
        curr_row = start_row + 5
        power_row = start_row + 6
        power_density_row = start_row + 7

        ts = timestamp or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        c_res = "∞" if has_ocv else ""
        c_volt: int | float | str = _to_cell_value(ocv_value) if has_ocv else ""

        start_idx = col_letter_to_index(start_col)
        col_letters = [col_index_to_letter(start_idx + i) for i in range(count)]

        rows: list[list[Any]] = [
            [sample_name, "测试时间", ts],
            ["", "照度 (Lux)", ""],
            ["", "色温 (K)", ""],
            ["", "电阻 (Ω)", c_res, *[_to_cell_value(x) for x in load_res]],
            ["", "电压 (V)", c_volt, *[_to_cell_value(x) for x in load_volt]],
            ["", "电流 (μA)", "", *[_to_cell_value(x) for x in load_curr]],
            [
                "",
                "功率 (μW)",
                "",
                *[f"={col}{volt_row}*{col}{curr_row}" for col in col_letters],
            ],
            [
                "",
                "单位面积功率 (μW/cm^2)",
                "",
                *[f"={col}{power_row}/{area_cell}" for col in col_letters],
            ],
        ]

        end_col = col_index_to_letter(start_idx + count - 1) if count > 0 else "C"
        value_ranges = [
            {
                "range": f"{sheet_id}!A{start_row}:{end_col}{end_row}",
                "values": rows,
            }
        ]
        url = (
            f"{FEISHU_API_BASE}/sheets/v2/spreadsheets/"
            f"{urllib.parse.quote(spreadsheet_token)}/values_batch_update"
        )
        self._request_json(
            "POST",
            url,
            payload={"valueRanges": value_ranges},
            headers=self._auth_headers(),
        )
        return {
            "sample_name": sample_name,
            "start_row": start_row,
            "end_row": end_row,
            "load_count": count,
            "has_ocv": has_ocv,
            "timestamp": ts,
        }
