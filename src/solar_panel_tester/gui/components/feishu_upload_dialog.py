"""上传到飞书前的目标子表选择对话框（支持选择已有子表或新建子表）。"""
from __future__ import annotations

import logging
import threading
import tkinter as tk
from tkinter import messagebox

import customtkinter as ctk

from ...data.feishu import (
    FeishuConfig,
    FeishuSheetsClient,
    next_sample_name_and_row,
    save_feishu_config,
)
from ..theme import CTK_COLORS, CTK_FONT_BOLD, CTK_FONT_SMALL, CTK_FONT_UI


class FeishuUploadDialog(ctk.CTkToplevel):
    """选择已有子表追加 DUT+1，或新建子表从 DUT1 开始写入。"""

    def __init__(
        self,
        master,
        cfg: FeishuConfig,
        spreadsheet_token: str,
        resistances: list,
        voltages: list,
        currents: list,
        *,
        timestamp: str | None = None,
        on_success=None,
    ):
        super().__init__(master)
        self.cfg = cfg
        self.spreadsheet_token = spreadsheet_token
        self.resistances = resistances
        self.voltages = voltages
        self.currents = currents
        self.timestamp = timestamp
        self.on_success = on_success

        self._client = FeishuSheetsClient(cfg.app_id, cfg.app_secret)
        self._sheets: list[dict] = []
        self._sheet_map: dict[str, str] = {}  # title -> sheet_id
        self._sheet_titles: dict[str, str] = {}  # sheet_id -> title
        self._scan_seq = 0
        self._uploading = False

        self.title("上传到飞书 — 选择目标子表")
        self.resizable(False, False)
        self.configure(fg_color=CTK_COLORS["bg"])
        self.transient(master)
        self.grab_set()

        self._mode_var = tk.StringVar(value="existing")
        self._new_title_var = tk.StringVar(value="")
        self._new_title_var.trace_add("write", lambda *_: self._update_preview_for_new())

        self._build_ui()
        self.update_idletasks()
        w = max(500, self.winfo_reqwidth())
        h = max(320, self.winfo_reqheight())
        self.geometry(f"{w}x{h}")

        self._load_sheets()

    def _build_ui(self):
        root = ctk.CTkFrame(self, fg_color="transparent")
        root.pack(fill="both", expand=True, padx=18, pady=16)

        ctk.CTkLabel(
            root,
            text=f"当前待上传：{len(self.resistances)} 组采集数据",
            font=CTK_FONT_BOLD,
            text_color=CTK_COLORS["text"],
            anchor="w",
        ).pack(fill="x", pady=(0, 10))

        card = ctk.CTkFrame(
            root,
            fg_color=CTK_COLORS["surface"],
            border_color=CTK_COLORS["border"],
            border_width=1,
            corner_radius=10,
        )
        card.pack(fill="x", pady=(0, 12))
        inner = ctk.CTkFrame(card, fg_color="transparent")
        inner.pack(fill="x", padx=14, pady=12)

        # 选项 1：已有子表
        self._radio_existing = ctk.CTkRadioButton(
            inner,
            text="写入已有子表（在最后一个 DUT 基础上 +1，留空 5 行）",
            variable=self._mode_var,
            value="existing",
            font=CTK_FONT_UI,
            text_color=CTK_COLORS["text"],
            command=self._on_mode_changed,
        )
        self._radio_existing.pack(anchor="w", pady=(0, 6))

        existing_row = ctk.CTkFrame(inner, fg_color="transparent")
        existing_row.pack(fill="x", padx=(24, 0), pady=(0, 12))

        self._sheet_combo = ctk.CTkComboBox(
            existing_row,
            values=["正在拉取子表列表..."],
            height=30,
            corner_radius=8,
            font=CTK_FONT_UI,
            fg_color=CTK_COLORS["input_bg"],
            border_color=CTK_COLORS["border"],
            text_color=CTK_COLORS["text"],
            dropdown_fg_color=CTK_COLORS["surface"],
            dropdown_text_color=CTK_COLORS["text"],
            command=self._on_sheet_selected,
        )
        self._sheet_combo.pack(side="left", fill="x", expand=True)
        self._sheet_combo.configure(state="disabled")

        self._refresh_btn = ctk.CTkButton(
            existing_row,
            text="刷新",
            width=62,
            height=30,
            corner_radius=8,
            font=CTK_FONT_SMALL,
            fg_color=CTK_COLORS["btn_sec"],
            hover_color=CTK_COLORS["btn_sec_hover"],
            text_color=CTK_COLORS["text"],
            border_color=CTK_COLORS["btn_sec_border"],
            border_width=1,
            command=self._load_sheets,
        )
        self._refresh_btn.pack(side="left", padx=(8, 0))

        # 选项 2：新建子表
        self._radio_new = ctk.CTkRadioButton(
            inner,
            text="新建子表标签页（从 DUT1 开始写入）",
            variable=self._mode_var,
            value="new",
            font=CTK_FONT_UI,
            text_color=CTK_COLORS["text"],
            command=self._on_mode_changed,
        )
        self._radio_new.pack(anchor="w", pady=(0, 6))

        new_row = ctk.CTkFrame(inner, fg_color="transparent")
        new_row.pack(fill="x", padx=(24, 0))

        self._new_entry = ctk.CTkEntry(
            new_row,
            textvariable=self._new_title_var,
            placeholder_text="输入新标签页名称，如 XX-强光",
            height=30,
            corner_radius=8,
            font=CTK_FONT_UI,
            fg_color=CTK_COLORS["input_bg"],
            border_color=CTK_COLORS["border"],
            text_color=CTK_COLORS["text"],
        )
        self._new_entry.pack(fill="x", expand=True)
        self._new_entry.configure(state="disabled")

        # 预览提示
        self._preview_label = ctk.CTkLabel(
            root,
            text="正在读取飞书表格的子表列表...",
            font=CTK_FONT_SMALL,
            text_color=CTK_COLORS["muted"],
            anchor="w",
            justify="left",
            wraplength=460,
        )
        self._preview_label.pack(fill="x", pady=(0, 14))

        # 底部按钮
        btn_row = ctk.CTkFrame(root, fg_color="transparent")
        btn_row.pack(fill="x")

        self._confirm_btn = ctk.CTkButton(
            btn_row,
            text="确认上传",
            width=108,
            height=32,
            corner_radius=8,
            font=CTK_FONT_BOLD,
            fg_color=CTK_COLORS["primary"],
            hover_color=CTK_COLORS["primary_hover"],
            text_color="#FFFFFF",
            state="disabled",
            command=self._on_confirm,
        )
        self._confirm_btn.pack(side="right")

        ctk.CTkButton(
            btn_row,
            text="取消",
            width=76,
            height=32,
            corner_radius=8,
            font=CTK_FONT_SMALL,
            fg_color=CTK_COLORS["btn_sec"],
            hover_color=CTK_COLORS["btn_sec_hover"],
            text_color=CTK_COLORS["text"],
            border_color=CTK_COLORS["btn_sec_border"],
            border_width=1,
            command=self.destroy,
        ).pack(side="right", padx=(0, 8))

    def _set_preview(self, text: str, tone: str = "muted"):
        color_map = {
            "ok": CTK_COLORS["success"],
            "warn": CTK_COLORS["warn"],
            "err": CTK_COLORS["danger"],
            "muted": CTK_COLORS["muted"],
            "primary": CTK_COLORS["primary"],
        }
        self._preview_label.configure(
            text=text,
            text_color=color_map.get(tone, CTK_COLORS["muted"]),
        )

    def _load_sheets(self):
        self._refresh_btn.configure(state="disabled")
        self._sheet_combo.configure(state="disabled")
        self._confirm_btn.configure(state="disabled")
        self._set_preview("正在读取飞书表格的子表列表...", "primary")

        def task():
            try:
                sheets = self._client.list_sheets(self.spreadsheet_token)
                self.after(0, lambda s=sheets: self._on_sheets_loaded(s))
            except Exception as exc:
                logging.error("读取飞书子表列表失败: %s", exc)
                self.after(0, lambda e=str(exc): self._on_sheets_error(e))

        threading.Thread(target=task, daemon=True).start()

    def _on_sheets_loaded(self, sheets: list[dict]):
        self._refresh_btn.configure(state="normal")
        self._sheets = sheets
        self._sheet_map.clear()
        self._sheet_titles.clear()

        titles: list[str] = []
        default_title = ""
        for s in sheets:
            title = s["title"]
            sid = s["sheet_id"]
            # 防止极少数重名标签页冲突
            display = title if title not in self._sheet_map else f"{title} ({sid})"
            self._sheet_map[display] = sid
            self._sheet_titles[sid] = title
            titles.append(display)
            if self.cfg.sheet_id and sid == self.cfg.sheet_id:
                default_title = display

        if titles:
            self._sheet_combo.configure(values=titles)
            chosen = default_title or titles[0]
            self._sheet_combo.set(chosen)
            if self._mode_var.get() == "existing":
                self._sheet_combo.configure(state="readonly")
                self._on_sheet_selected(chosen)
            else:
                self._update_preview_for_new()
        else:
            self._mode_var.set("new")
            self._radio_existing.configure(state="disabled")
            self._on_mode_changed()

    def _on_sheets_error(self, err: str):
        self._refresh_btn.configure(state="normal")
        self._set_preview(f"读取子表失败：{err}", "err")

    def _on_mode_changed(self):
        if self._uploading:
            return
        mode = self._mode_var.get()
        if mode == "existing":
            self._new_entry.configure(state="disabled")
            if self._sheet_map:
                self._sheet_combo.configure(state="readonly")
                self._on_sheet_selected(self._sheet_combo.get())
            else:
                self._confirm_btn.configure(state="disabled")
                self._set_preview("暂无可选已有子表，请切换为「新建子表」", "warn")
        else:
            self._sheet_combo.configure(state="disabled")
            self._new_entry.configure(state="normal")
            self._new_entry.focus_set()
            self._update_preview_for_new()

    def _update_preview_for_new(self):
        if self._mode_var.get() != "new" or self._uploading:
            return
        name = self._new_title_var.get().strip()
        if not name:
            self._confirm_btn.configure(state="disabled")
            self._set_preview("请输入新子表标签页名称，创建后将从 DUT1（起始行 R7）开始写入", "muted")
            return
        existing_names = {s["title"] for s in self._sheets}
        if name in existing_names:
            self._confirm_btn.configure(state="disabled")
            self._set_preview(f"已存在名为「{name}」的子表，请切换为「写入已有子表」或换一个名称", "warn")
            return
        self._confirm_btn.configure(state="normal")
        self._set_preview(f"将新建子表「{name}」并写入 DUT1（起始行 R7）", "ok")

    def _on_sheet_selected(self, selected_display: str):
        if self._mode_var.get() != "existing" or self._uploading:
            return
        sheet_id = self._sheet_map.get(selected_display)
        if not sheet_id:
            return
        self._scan_seq += 1
        seq = self._scan_seq
        self._confirm_btn.configure(state="disabled")
        self._set_preview(f"正在扫描「{selected_display}」中的历史样品...", "primary")

        def task():
            try:
                blocks = self._client.discover_sample_blocks(
                    self.spreadsheet_token, sheet_id, max_rows=500
                )
                self.after(0, lambda b=blocks: self._on_blocks_scanned(seq, selected_display, b))
            except Exception as exc:
                self.after(0, lambda e=str(exc): self._on_blocks_error(seq, e))

        threading.Thread(target=task, daemon=True).start()

    def _on_blocks_scanned(self, seq: int, display: str, blocks: list):
        if seq != self._scan_seq or self._mode_var.get() != "existing":
            return
        next_name, next_row = next_sample_name_and_row(blocks, gap_rows=5)
        self._confirm_btn.configure(state="normal")
        if blocks:
            self._set_preview(
                f"「{display}」已有 {len(blocks)} 组历史样品 → 将追加 {next_name}（留空 5 行，起始行 R{next_row}）",
                "ok",
            )
        else:
            self._set_preview(
                f"「{display}」暂无历史样品 → 将从 {next_name}（起始行 R{next_row}）开始写入",
                "ok",
            )

    def _on_blocks_error(self, seq: int, err: str):
        if seq != self._scan_seq:
            return
        self._set_preview(f"扫描样品失败：{err}", "err")

    def _set_controls_busy(self, busy: bool):
        self._uploading = busy
        state = "disabled" if busy else "normal"
        self._confirm_btn.configure(state=state, text="上传中..." if busy else "确认上传")
        self._radio_existing.configure(state=state if self._sheet_map else "disabled")
        self._radio_new.configure(state=state)
        self._refresh_btn.configure(state=state)
        if busy:
            self._sheet_combo.configure(state="disabled")
            self._new_entry.configure(state="disabled")
        else:
            self._on_mode_changed()

    def _on_confirm(self):
        if self._uploading:
            return
        mode = self._mode_var.get()
        if mode == "existing":
            display = self._sheet_combo.get()
            sheet_id = self._sheet_map.get(display)
            if not sheet_id:
                messagebox.showwarning("提示", "请先选择一个目标子表", parent=self)
                return
            sheet_title = self._sheet_titles.get(sheet_id, display)
            new_title = None
        else:
            new_title = self._new_title_var.get().strip()
            if not new_title:
                messagebox.showwarning("提示", "请输入新子表名称", parent=self)
                return
            sheet_id = ""
            sheet_title = new_title

        self._set_controls_busy(True)
        self._set_preview(
            f"正在新建子表「{new_title}」并上传..." if new_title else f"正在上传到「{sheet_title}」...",
            "primary",
        )

        def task():
            try:
                target_id = sheet_id
                target_title = sheet_title
                created = False
                if new_title:
                    info = self._client.create_sheet(self.spreadsheet_token, new_title)
                    target_id = info["sheet_id"]
                    target_title = info["title"]
                    created = True

                result = self._client.append_sample_block(
                    self.spreadsheet_token,
                    target_id,
                    self.resistances,
                    self.voltages,
                    self.currents,
                    timestamp=self.timestamp,
                    start_col=self.cfg.start_col,
                    gap_rows=5,
                )
                result["sheet_id"] = target_id
                result["sheet_title"] = target_title
                result["created_sheet"] = created

                # 记住最近一次上传的目标子表，方便下次默认选中
                self.cfg.sheet_id = target_id
                try:
                    save_feishu_config(self.cfg)
                except Exception:
                    pass

                self.after(0, lambda r=result: self._on_upload_done(r))
            except Exception as exc:
                logging.error("上传飞书失败: %s", exc)
                self.after(0, lambda e=str(exc): self._on_upload_failed(e))

        threading.Thread(target=task, daemon=True).start()

    def _on_upload_done(self, result: dict):
        ocv_note = "含 OCV + " if result["has_ocv"] else ""
        created_note = "（已新建）" if result.get("created_sheet") else ""
        msg = (
            f"已成功写入 {result['sample_name']} 到飞书\n"
            f"子表：{result['sheet_title']}{created_note}\n"
            f"行号：R{result['start_row']}–R{result['end_row']}\n"
            f"数据：{ocv_note}{result['load_count']} 个带载点｜时间：{result['timestamp']}"
        )
        logging.info(msg.replace("\n", " "))
        parent = self.master
        self.destroy()
        if callable(self.on_success):
            self.on_success(result)
        messagebox.showinfo("上传成功", msg, parent=parent)

    def _on_upload_failed(self, err: str):
        self._set_controls_busy(False)
        self._set_preview(f"上传失败：{err}", "err")
        messagebox.showerror("上传飞书失败", err, parent=self)
