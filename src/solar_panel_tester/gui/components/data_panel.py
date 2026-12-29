"""现代化圆角数据记录面板（Treeview 跟随深浅主题实时刷新）。"""
from __future__ import annotations

import logging
import tkinter as tk
from tkinter import messagebox, ttk

import customtkinter as ctk

from ..theme import (
    CTK_COLORS,
    CTK_FONT_BOLD,
    CTK_FONT_SMALL,
    apply_treeview_theme,
    load_theme_mode,
)


class DataPanel(ctk.CTkFrame):
    def __init__(
        self,
        master,
        data_manager,
        on_upload_feishu=None,
        on_open_feishu_settings=None,
    ):
        super().__init__(
            master,
            fg_color=CTK_COLORS["surface"],
            border_color=CTK_COLORS["border"],
            border_width=1,
            corner_radius=12,
        )
        self.data_manager = data_manager
        self._on_upload_feishu = on_upload_feishu
        self._on_open_feishu_settings = on_open_feishu_settings

        self.create_widgets()

    def create_widgets(self):
        inner = ctk.CTkFrame(self, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=14, pady=12)

        # 顶栏：标题 + 飞书/清除操作
        toolbar = ctk.CTkFrame(inner, fg_color="transparent")
        toolbar.pack(fill="x", pady=(0, 8))

        ctk.CTkLabel(
            toolbar,
            text="数据记录（Ω / V / μA）",
            font=CTK_FONT_BOLD,
            text_color=CTK_COLORS["text"],
        ).pack(side="left")

        self.clear_data_button = ctk.CTkButton(
            toolbar,
            text="清除数据",
            width=82,
            height=28,
            corner_radius=8,
            font=CTK_FONT_SMALL,
            fg_color=CTK_COLORS["btn_sec"],
            hover_color=CTK_COLORS["btn_sec_hover"],
            text_color=CTK_COLORS["text"],
            border_color=CTK_COLORS["btn_sec_border"],
            border_width=1,
            command=self.confirm_clear_data,
        )
        self.clear_data_button.pack(side="right")

        self.feishu_upload_button = ctk.CTkButton(
            toolbar,
            text="上传到飞书",
            width=96,
            height=28,
            corner_radius=8,
            font=CTK_FONT_SMALL,
            fg_color=CTK_COLORS["primary"],
            hover_color=CTK_COLORS["primary_hover"],
            text_color="#FFFFFF",
            command=self._handle_upload_feishu,
        )
        self.feishu_upload_button.pack(side="right", padx=(0, 8))

        self.feishu_settings_button = ctk.CTkButton(
            toolbar,
            text="飞书设置...",
            width=88,
            height=28,
            corner_radius=8,
            font=CTK_FONT_SMALL,
            fg_color=CTK_COLORS["btn_sec"],
            hover_color=CTK_COLORS["btn_sec_hover"],
            text_color=CTK_COLORS["text"],
            border_color=CTK_COLORS["btn_sec_border"],
            border_width=1,
            command=self._handle_open_feishu_settings,
        )
        self.feishu_settings_button.pack(side="right", padx=(0, 8))

        # Treeview 外框
        table_wrap = ctk.CTkFrame(
            inner,
            fg_color=CTK_COLORS["surface"],
            border_color=CTK_COLORS["border"],
            border_width=1,
            corner_radius=8,
        )
        table_wrap.pack(fill="both", expand=True)

        self.tree = ttk.Treeview(
            table_wrap,
            height=3,
            show="tree headings",
            style="DataPanel.Treeview",
        )
        self.tree["columns"] = ("col1", "col2")

        self.tree.column("#0", width=200, minwidth=160, stretch=tk.NO)
        self.tree.heading("#0", text="设备 / 参数")

        for col_name in ("col1", "col2"):
            self.tree.column(col_name, width=96, minwidth=84, stretch=tk.NO, anchor=tk.CENTER)
        self.tree.heading("col1", text="触发1")
        self.tree.heading("col2", text="触发2")

        self.tree.insert("", tk.END, text="IT8811 (电阻 Ω)")
        self.tree.insert("", tk.END, text="DMM6500 (电压 V)")
        self.tree.insert("", tk.END, text="34461A (电流 μA)")

        scroll_row = tk.Frame(table_wrap, bd=0, highlightthickness=0)
        scroll_row.pack(side=tk.BOTTOM, fill=tk.X, padx=2, pady=(0, 2))
        self._hscrollbar = ttk.Scrollbar(scroll_row, orient=tk.HORIZONTAL, command=self.tree.xview)
        self._hscrollbar.pack(fill=tk.X, expand=True)
        self.tree.configure(xscrollcommand=self._hscrollbar.set)

        self.tree.pack(fill=tk.BOTH, expand=True, padx=2, pady=(2, 0))
        apply_treeview_theme(self, load_theme_mode())

    def apply_theme_mode(self, mode: str):
        apply_treeview_theme(self, mode)

    def _handle_open_feishu_settings(self):
        if self._on_open_feishu_settings:
            self._on_open_feishu_settings()

    def _handle_upload_feishu(self):
        if self._on_upload_feishu:
            self._on_upload_feishu()

    def add_data_column(self, col_index, resistance, voltage, current):
        col_name = f"col{col_index}"
        if col_name not in self.tree["columns"]:
            self.tree["columns"] = self.tree["columns"] + (col_name,)
            self.tree.column(col_name, width=96, minwidth=84, stretch=tk.NO, anchor=tk.CENTER)
            self.tree.heading(col_name, text=f"触发{col_index}")

        try:
            children = self.tree.get_children()
            if len(children) >= 3:
                self.tree.set(children[0], col_name, resistance)
                self.tree.set(children[1], col_name, voltage)
                self.tree.set(children[2], col_name, current)
        except Exception as exc:
            logging.error("更新表格失败: %s", exc)

    def confirm_clear_data(self):
        if not self.data_manager.data:
            messagebox.showinfo("提示", "表格中没有数据可清除")
            return
        if messagebox.askyesno("确认清除", "确定要清除所有测试数据吗？此操作不可撤销。", icon=messagebox.WARNING):
            self.clear_data()

    def clear_data(self):
        success, msg = self.data_manager.clear_data()
        if success:
            for item in self.tree.get_children():
                for col in list(self.tree["columns"]):
                    self.tree.set(item, col, "")
            logging.info(msg)
            messagebox.showinfo("成功", msg)
        else:
            messagebox.showerror("错误", msg)
