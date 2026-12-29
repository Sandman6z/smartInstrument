"""飞书云文档同步配置与上传对话框。"""
from __future__ import annotations

import logging
import threading
import tkinter as tk
from tkinter import messagebox, ttk

from ...data.feishu import (
    FeishuAPIError,
    FeishuConfig,
    FeishuSheetsClient,
    SampleBlock,
    load_feishu_config,
    next_sample_name_and_row,
    parse_sheet_url,
    save_feishu_config,
)
from ..theme import COLORS, FONT_UI, PRIMARY_BTN


class FeishuDialog(tk.Toplevel):
    """配置飞书凭证、子表与写入位置，并支持测试连接及立即上传。"""

    def __init__(self, master, data_manager, get_test_timestamp=None):
        super().__init__(master)
        self.data_manager = data_manager
        self.get_test_timestamp = get_test_timestamp
        self.config_data = load_feishu_config()
        self._sheet_items: dict[str, str] = {}  # display -> sheet_id
        self._sample_blocks: dict[str, SampleBlock] = {}  # sample_name -> SampleBlock

        self.title("飞书云文档同步设置")
        self.resizable(True, False)
        self.configure(bg=COLORS["bg"])
        self.transient(master)

        self._build_ui()
        self._load_into_form(self.config_data)
        self.update_idletasks()
        width = max(620, self.winfo_reqwidth() + 24)
        height = self.winfo_reqheight() + 16
        self.minsize(width, height)
        self.geometry(f"{width}x{height}")

    def _build_ui(self):
        root = ttk.Frame(self, padding="14", style="App.TFrame")
        root.pack(fill=tk.BOTH, expand=True)

        # ── 1. 应用凭证 ──
        cred_frame = ttk.LabelFrame(root, text="应用凭证（应用身份）", padding="10")
        cred_frame.pack(fill=tk.X, pady=(0, 8))

        row_id = ttk.Frame(cred_frame)
        row_id.pack(fill=tk.X, pady=3)
        ttk.Label(row_id, text="App ID:", width=12).pack(side=tk.LEFT)
        self.app_id_var = tk.StringVar()
        ttk.Entry(row_id, textvariable=self.app_id_var).pack(side=tk.LEFT, fill=tk.X, expand=True)

        row_secret = ttk.Frame(cred_frame)
        row_secret.pack(fill=tk.X, pady=3)
        ttk.Label(row_secret, text="App Secret:", width=12).pack(side=tk.LEFT)
        self.app_secret_var = tk.StringVar()
        self.secret_entry = ttk.Entry(row_secret, textvariable=self.app_secret_var, show="*")
        self.secret_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)

        self.show_secret_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            row_secret,
            text="显示",
            variable=self.show_secret_var,
            command=self._toggle_secret,
        ).pack(side=tk.LEFT, padx=(6, 0))

        ttk.Label(
            cred_frame,
            text="凭证仅保存在本机 %LOCALAPPDATA%\\solar-panel-tester\\feishu_config.json，不会提交到 Git。",
            foreground=COLORS["muted"],
            font=FONT_UI,
        ).pack(anchor=tk.W, pady=(4, 0))

        # ── 2. 目标表格 ──
        target_frame = ttk.LabelFrame(root, text="目标飞书表格", padding="10")
        target_frame.pack(fill=tk.X, pady=(0, 8))

        row_url = ttk.Frame(target_frame)
        row_url.pack(fill=tk.X, pady=3)
        ttk.Label(row_url, text="表格链接:", width=12).pack(side=tk.LEFT)
        self.url_var = tk.StringVar()
        ttk.Entry(row_url, textvariable=self.url_var).pack(side=tk.LEFT, fill=tk.X, expand=True)

        row_sheet = ttk.Frame(target_frame)
        row_sheet.pack(fill=tk.X, pady=3)
        ttk.Label(row_sheet, text="目标子表:", width=12).pack(side=tk.LEFT)
        self.sheet_var = tk.StringVar()
        self.sheet_combo = ttk.Combobox(row_sheet, textvariable=self.sheet_var)
        self.sheet_combo.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.sheet_combo.bind("<<ComboboxSelected>>", lambda _e: self._fetch_samples())
        ttk.Button(row_sheet, text="拉取子表列表", command=self._fetch_sheets).pack(
            side=tk.LEFT, padx=(6, 0)
        )

        # ── 3. 写入位置（按样品自动定位） ──
        pos_frame = ttk.LabelFrame(root, text="目标样品与写入位置（自动识别行号）", padding="10")
        pos_frame.pack(fill=tk.X, pady=(0, 8))

        row_sample = ttk.Frame(pos_frame)
        row_sample.pack(fill=tk.X, pady=3)
        ttk.Label(row_sample, text="目标样品:", width=12).pack(side=tk.LEFT)
        self.sample_var = tk.StringVar()
        self.sample_combo = ttk.Combobox(row_sample, textvariable=self.sample_var)
        self.sample_combo.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.sample_combo.bind("<<ComboboxSelected>>", self._on_sample_selected)
        ttk.Button(row_sample, text="扫描样品", command=self._fetch_samples).pack(
            side=tk.LEFT, padx=(6, 0)
        )

        row_pos = ttk.Frame(pos_frame)
        row_pos.pack(fill=tk.X, pady=3)
        ttk.Label(row_pos, text="起始列:", width=8).pack(side=tk.LEFT)
        self.start_col_var = tk.StringVar()
        ttk.Entry(row_pos, textvariable=self.start_col_var, width=6).pack(side=tk.LEFT, padx=(0, 12))

        ttk.Label(row_pos, text="电阻行:").pack(side=tk.LEFT)
        self.res_row_var = tk.StringVar()
        ttk.Entry(row_pos, textvariable=self.res_row_var, width=5).pack(side=tk.LEFT, padx=(4, 12))

        ttk.Label(row_pos, text="电压行:").pack(side=tk.LEFT)
        self.volt_row_var = tk.StringVar()
        ttk.Entry(row_pos, textvariable=self.volt_row_var, width=5).pack(side=tk.LEFT, padx=(4, 12))

        ttk.Label(row_pos, text="电流行:").pack(side=tk.LEFT)
        self.curr_row_var = tk.StringVar()
        ttk.Entry(row_pos, textvariable=self.curr_row_var, width=5).pack(side=tk.LEFT, padx=(4, 0))

        row_time = ttk.Frame(pos_frame)
        row_time.pack(fill=tk.X, pady=(4, 0))
        self.write_time_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            row_time,
            text="写入测试时间到 C 列（默认关闭，保留人工填写），行号:",
            variable=self.write_time_var,
        ).pack(side=tk.LEFT)
        self.time_row_var = tk.StringVar()
        ttk.Entry(row_time, textvariable=self.time_row_var, width=5).pack(side=tk.LEFT, padx=(6, 0))

        ttk.Label(
            pos_frame,
            text=(
                "写入规则：自动追加新样品块（无历史写 DUT1，否则最大编号+1，与上一块间隔 5 空行）；"
                "电阻/电压/电流统一保留 4 位小数，按 7500→100 Ω 排列；自动补全功率与单位面积功率公式。"
            ),
            foreground=COLORS["muted"],
            font=FONT_UI,
            wraplength=560,
        ).pack(anchor=tk.W, pady=(4, 0))

        # ── 4. 状态与操作按钮 ──
        self.status_var = tk.StringVar(value="就绪：填写 Feishu-Claw 的 App ID 与 App Secret 后可测试连接")
        self.status_label = ttk.Label(
            root,
            textvariable=self.status_var,
            foreground=COLORS["muted"],
            wraplength=540,
        )
        self.status_label.pack(fill=tk.X, pady=(2, 8))

        btn_frame = ttk.Frame(root, style="App.TFrame")
        btn_frame.pack(fill=tk.X, pady=(4, 0))

        ttk.Button(btn_frame, text="测试连接", command=self._test_connection).pack(side=tk.LEFT)
        ttk.Button(btn_frame, text="保存设置", command=self._save_only).pack(side=tk.LEFT, padx=(8, 0))
        self.upload_btn = tk.Button(
            btn_frame,
            text="立即上传当前数据",
            command=self._upload_now,
            padx=12,
            pady=4,
            **PRIMARY_BTN,
        )
        self.upload_btn.pack(side=tk.RIGHT)
        ttk.Button(btn_frame, text="关闭", command=self.destroy).pack(side=tk.RIGHT, padx=(0, 8))

    def _toggle_secret(self):
        self.secret_entry.config(show="" if self.show_secret_var.get() else "*")

    def _load_into_form(self, cfg: FeishuConfig):
        self.app_id_var.set(cfg.app_id)
        self.app_secret_var.set(cfg.app_secret)
        self.url_var.set(cfg.spreadsheet_url)
        self.sheet_var.set(cfg.sheet_id)
        self.sample_var.set(cfg.sample_name)
        self.start_col_var.set(cfg.start_col)
        self.res_row_var.set(str(cfg.resistance_row))
        self.volt_row_var.set(str(cfg.voltage_row))
        self.curr_row_var.set(str(cfg.current_row))
        self.write_time_var.set(cfg.write_time)
        self.time_row_var.set(str(cfg.time_row))

    def _on_sample_selected(self, _event=None):
        block = self._sample_blocks.get(self.sample_var.get().strip())
        if not block:
            return
        self.res_row_var.set(str(block.resistance_row))
        self.volt_row_var.set(str(block.voltage_row))
        self.curr_row_var.set(str(block.current_row))
        if block.time_row is not None:
            self.time_row_var.set(str(block.time_row))
        self._set_status(f"已匹配 {block.name}：{block.summary}", COLORS["success"])

    def _read_form(self) -> FeishuConfig:
        raw_sheet = self.sheet_var.get().strip()
        sheet_id = self._sheet_items.get(raw_sheet, raw_sheet)
        if not sheet_id:
            _, parsed_sheet = parse_sheet_url(self.url_var.get().strip())
            sheet_id = parsed_sheet
        return FeishuConfig(
            app_id=self.app_id_var.get().strip(),
            app_secret=self.app_secret_var.get().strip(),
            spreadsheet_url=self.url_var.get().strip(),
            sheet_id=sheet_id,
            sample_name=self.sample_var.get().strip() or "样品No.1",
            start_col=self.start_col_var.get().strip().upper() or "D",
            resistance_row=int(self.res_row_var.get().strip()),
            voltage_row=int(self.volt_row_var.get().strip()),
            current_row=int(self.curr_row_var.get().strip()),
            write_time=bool(self.write_time_var.get()),
            time_row=int(self.time_row_var.get().strip() or "7"),
        )

    def _set_status(self, text: str, color: str | None = None):
        self.status_var.set(text)
        self.status_label.config(foreground=color or COLORS["muted"])

    def _save_only(self) -> FeishuConfig | None:
        try:
            cfg = self._read_form()
            save_feishu_config(cfg)
            self.config_data = cfg
            self._set_status("配置已保存到本机", COLORS["success"])
            return cfg
        except Exception as exc:
            self._set_status(f"配置无效: {exc}", COLORS["danger"])
            messagebox.showerror("配置错误", str(exc), parent=self)
            return None

    def _fetch_sheets(self, show_success_prefix: str = "已拉取子表"):
        try:
            cfg = self._read_form()
            token, url_sheet_id = parse_sheet_url(cfg.spreadsheet_url)
        except Exception as exc:
            self._set_status(f"参数错误: {exc}", COLORS["danger"])
            return

        self._set_status("正在连接飞书拉取子表列表...", COLORS["primary"])

        def task():
            try:
                client = FeishuSheetsClient(cfg.app_id, cfg.app_secret)
                sheets = client.list_sheets(token)

                def _done():
                    self._sheet_items.clear()
                    values = []
                    selected = ""
                    target_id = cfg.sheet_id or url_sheet_id
                    for s in sheets:
                        display = f"{s['title']} ({s['sheet_id']})"
                        self._sheet_items[display] = s["sheet_id"]
                        values.append(display)
                        if target_id and s["sheet_id"] == target_id:
                            selected = display
                    self.sheet_combo["values"] = values
                    if selected:
                        self.sheet_var.set(selected)
                    elif values:
                        self.sheet_var.set(values[0])
                    self._set_status(
                        f"{show_success_prefix}：共 {len(sheets)} 个子表，正在扫描样品...",
                        COLORS["success"],
                    )
                    self._fetch_samples(silent_prefix=show_success_prefix)

                self.after(0, _done)
            except Exception as exc:
                logging.error("拉取飞书子表失败: %s", exc)
                self.after(0, lambda e=str(exc): self._set_status(e, COLORS["danger"]))

        threading.Thread(target=task, daemon=True).start()

    def _fetch_samples(self, silent_prefix: str | None = None):
        try:
            cfg = self._read_form()
            token, url_sheet_id = parse_sheet_url(cfg.spreadsheet_url)
            sheet_id = cfg.sheet_id or url_sheet_id
            if not sheet_id:
                raise ValueError("请先选择目标子表")
        except Exception as exc:
            self._set_status(f"参数错误: {exc}", COLORS["danger"])
            return

        if not silent_prefix:
            self._set_status(f"正在扫描子表 {sheet_id} 中的样品块...", COLORS["primary"])

        def task():
            try:
                client = FeishuSheetsClient(cfg.app_id, cfg.app_secret)
                blocks = client.discover_sample_blocks(token, sheet_id)

                def _done():
                    self._sample_blocks = {b.name: b for b in blocks}
                    names = [b.name for b in blocks]
                    self.sample_combo["values"] = names
                    next_name, next_start = next_sample_name_and_row(blocks, gap_rows=5)
                    if not names:
                        self._set_status(
                            f"该子表暂无历史样品 → 下次上传将新建 {next_name}（起始行 R{next_start}）",
                            COLORS["success"],
                        )
                        return
                    target = cfg.sample_name if cfg.sample_name in self._sample_blocks else names[0]
                    self.sample_var.set(target)
                    block = self._sample_blocks[target]
                    self.res_row_var.set(str(block.resistance_row))
                    self.volt_row_var.set(str(block.voltage_row))
                    self.curr_row_var.set(str(block.current_row))
                    if block.time_row is not None:
                        self.time_row_var.set(str(block.time_row))
                    prefix = f"{silent_prefix}，" if silent_prefix else ""
                    self._set_status(
                        f"{prefix}识别到 {len(names)} 组历史样品 → 下次上传将追加 {next_name}（留空 5 行，起始行 R{next_start}）",
                        COLORS["success"],
                    )

                self.after(0, _done)
            except Exception as exc:
                logging.error("扫描飞书样品块失败: %s", exc)
                self.after(0, lambda e=str(exc): self._set_status(e, COLORS["danger"]))

        threading.Thread(target=task, daemon=True).start()

    def _test_connection(self):
        self._fetch_sheets(show_success_prefix="连接成功")

    def _upload_now(self):
        cfg = self._save_only()
        if cfg is None:
            return
        if not self.data_manager.data or self.data_manager.column_count == 0:
            messagebox.showinfo("提示", "当前没有测试数据可上传", parent=self)
            return

        try:
            token, url_sheet_id = parse_sheet_url(cfg.spreadsheet_url)
            sheet_id = cfg.sheet_id or url_sheet_id
            if not sheet_id:
                raise ValueError("请先选择目标子表")
        except Exception as exc:
            self._set_status(f"参数错误: {exc}", COLORS["danger"])
            return

        resistances = list(self.data_manager.data[0])
        voltages = list(self.data_manager.data[1])
        currents = list(self.data_manager.data[2]) if len(self.data_manager.data) > 2 else []

        ts = self.get_test_timestamp() if callable(self.get_test_timestamp) else None
        self.upload_btn.config(state=tk.DISABLED)
        self._set_status(f"正在追加写入 {len(resistances)} 组数据到飞书...", COLORS["primary"])

        def task():
            try:
                client = FeishuSheetsClient(cfg.app_id, cfg.app_secret)
                result = client.append_sample_block(
                    token,
                    sheet_id,
                    resistances,
                    voltages,
                    currents,
                    timestamp=ts,
                    start_col=cfg.start_col,
                    gap_rows=5,
                )

                def _ok():
                    self.upload_btn.config(state=tk.NORMAL)
                    ocv_note = "含 OCV + " if result["has_ocv"] else ""
                    msg = (
                        f"已成功追加 {result['sample_name']} 到飞书\n"
                        f"子表：{sheet_id}｜行：R{result['start_row']}–R{result['end_row']}\n"
                        f"数据：{ocv_note}{result['load_count']} 个带载点｜时间：{result['timestamp']}"
                    )
                    self._set_status(msg.replace("\n", " "), COLORS["success"])
                    messagebox.showinfo("上传成功", msg, parent=self)
                    self._fetch_samples(silent_prefix="上传完成")

                self.after(0, _ok)
            except (FeishuAPIError, ValueError, Exception) as exc:
                logging.error("上传飞书失败: %s", exc)

                def _err(err=str(exc)):
                    self.upload_btn.config(state=tk.NORMAL)
                    self._set_status(err, COLORS["danger"])
                    messagebox.showerror("上传失败", err, parent=self)

                self.after(0, _err)

        threading.Thread(target=task, daemon=True).start()
