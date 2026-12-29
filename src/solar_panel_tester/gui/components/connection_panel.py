"""现代化圆角设备连接面板（支持深浅双主题一键切换）。"""
from __future__ import annotations

import logging
import threading
import tkinter as tk
from tkinter import messagebox

import customtkinter as ctk

from ..theme import CTK_COLORS, CTK_FONT_BOLD, CTK_FONT_MONO, CTK_FONT_SMALL, CTK_FONT_UI


class ConnectionPanel(ctk.CTkFrame):
    def __init__(
        self,
        master,
        controller,
        on_connect_status_change=None,
        on_rescan=None,
        on_network_check=None,
        on_open_guide=None,
        on_toggle_theme=None,
        theme_mode="dark",
    ):
        super().__init__(
            master,
            fg_color=CTK_COLORS["surface"],
            border_color=CTK_COLORS["border"],
            border_width=1,
            corner_radius=12,
        )
        self.controller = controller
        self.on_connect_status_change = on_connect_status_change
        self.on_rescan = on_rescan
        self.on_network_check = on_network_check
        self.on_open_guide = on_open_guide
        self.on_toggle_theme = on_toggle_theme
        self._theme_mode = theme_mode

        self.device_info: dict[str, str] = {}
        self.connecting_status = {
            "it8811": False,
            "dmm6500": False,
            "keysight": False,
        }

        self.create_widgets()

    def _set_connecting(self, device_key, is_connecting):
        self.connecting_status[device_key] = is_connecting

    def _apply_badge(self, badge: ctk.CTkLabel, state: str, text: str):
        if state == "ok":
            badge.configure(
                text=f"● {text}",
                text_color=CTK_COLORS["success"],
                fg_color=CTK_COLORS["success_bg"],
            )
        elif state == "busy":
            badge.configure(
                text=f"● {text}",
                text_color=CTK_COLORS["warn"],
                fg_color=CTK_COLORS["warn_bg"],
            )
        else:
            badge.configure(
                text=f"● {text}",
                text_color=CTK_COLORS["danger"],
                fg_color=CTK_COLORS["danger_bg"],
            )

    def create_widgets(self):
        inner = ctk.CTkFrame(self, fg_color="transparent")
        inner.pack(fill="x", padx=14, pady=12)

        # 顶栏：标题 + 操作按钮 + 主题切换
        header = ctk.CTkFrame(inner, fg_color="transparent")
        header.pack(fill="x", pady=(0, 8))

        left_hdr = ctk.CTkFrame(header, fg_color="transparent")
        left_hdr.pack(side="left")
        ctk.CTkLabel(
            left_hdr,
            text="设备连接",
            font=CTK_FONT_BOLD,
            text_color=CTK_COLORS["text"],
        ).pack(side="left")

        self.status_label = ctk.CTkLabel(
            left_hdr,
            text="就绪",
            font=CTK_FONT_SMALL,
            text_color=CTK_COLORS["muted"],
        )
        self.status_label.pack(side="left", padx=(12, 0))

        right_hdr = ctk.CTkFrame(header, fg_color="transparent")
        right_hdr.pack(side="right")

        self.theme_button = ctk.CTkButton(
            right_hdr,
            text="☀ 浅色" if self._theme_mode == "dark" else "🌙 深色",
            width=82,
            height=28,
            corner_radius=8,
            font=CTK_FONT_SMALL,
            fg_color=CTK_COLORS["btn_sec"],
            hover_color=CTK_COLORS["btn_sec_hover"],
            text_color=CTK_COLORS["text"],
            border_color=CTK_COLORS["btn_sec_border"],
            border_width=1,
            command=self._handle_toggle_theme,
        )
        self.theme_button.pack(side="right", padx=(6, 0))

        self.guide_link = ctk.CTkButton(
            right_hdr,
            text="连接指南",
            width=80,
            height=28,
            corner_radius=8,
            font=CTK_FONT_SMALL,
            fg_color="transparent",
            hover_color=CTK_COLORS["btn_sec_hover"],
            text_color=CTK_COLORS["primary"],
            command=self._on_guide_clicked,
        )
        self.guide_link.pack(side="right", padx=(6, 0))

        self.net_check_button = ctk.CTkButton(
            right_hdr,
            text="网络自检",
            width=80,
            height=28,
            corner_radius=8,
            font=CTK_FONT_SMALL,
            fg_color=CTK_COLORS["btn_sec"],
            hover_color=CTK_COLORS["btn_sec_hover"],
            text_color=CTK_COLORS["text"],
            border_color=CTK_COLORS["btn_sec_border"],
            border_width=1,
            command=self._on_net_check_clicked,
        )
        self.net_check_button.pack(side="right", padx=(6, 0))

        self.rescan_button = ctk.CTkButton(
            right_hdr,
            text="重新扫描",
            width=84,
            height=28,
            corner_radius=8,
            font=CTK_FONT_SMALL,
            fg_color=CTK_COLORS["btn_sec"],
            hover_color=CTK_COLORS["btn_sec_hover"],
            text_color=CTK_COLORS["text"],
            border_color=CTK_COLORS["btn_sec_border"],
            border_width=1,
            command=self.rescan_devices,
        )
        self.rescan_button.pack(side="right")

        # 3 行仪器地址选择（紧凑对齐）
        rows_wrap = ctk.CTkFrame(inner, fg_color="transparent")
        rows_wrap.pack(fill="x")
        rows_wrap.grid_columnconfigure(1, weight=1)

        (
            self.it8811_resource,
            self.it8811_button,
            self.it8811_status,
        ) = self._build_device_row(rows_wrap, 0, "IT8811 负载", self.connect_it8811)
        (
            self.dmm6500_resource,
            self.dmm6500_button,
            self.dmm6500_status,
        ) = self._build_device_row(rows_wrap, 1, "DMM6500 电压", self.connect_dmm6500)
        (
            self.keysight_resource,
            self.keysight_button,
            self.keysight_status,
        ) = self._build_device_row(rows_wrap, 2, "34461A 电流", self.connect_keysight)

    def _build_device_row(self, parent, row: int, label: str, cmd):
        ctk.CTkLabel(
            parent,
            text=label,
            width=96,
            anchor="w",
            font=CTK_FONT_UI,
            text_color=CTK_COLORS["muted"],
        ).grid(row=row, column=0, sticky="w", pady=3, padx=(0, 8))

        combo = ctk.CTkComboBox(
            parent,
            values=[""],
            height=28,
            corner_radius=8,
            font=CTK_FONT_MONO,
            fg_color=CTK_COLORS["input_bg"],
            border_color=CTK_COLORS["border"],
            border_width=1,
            button_color=CTK_COLORS["btn_sec"],
            button_hover_color=CTK_COLORS["btn_sec_hover"],
            text_color=CTK_COLORS["text"],
            dropdown_fg_color=CTK_COLORS["surface"],
            dropdown_text_color=CTK_COLORS["text"],
            dropdown_hover_color=CTK_COLORS["btn_sec_hover"],
        )
        combo.set("")
        combo.grid(row=row, column=1, sticky="ew", pady=3, padx=(0, 8))

        btn = ctk.CTkButton(
            parent,
            text="连接",
            width=72,
            height=28,
            corner_radius=8,
            font=CTK_FONT_SMALL,
            fg_color=CTK_COLORS["btn_sec"],
            hover_color=CTK_COLORS["btn_sec_hover"],
            text_color=CTK_COLORS["text"],
            border_color=CTK_COLORS["btn_sec_border"],
            border_width=1,
            command=cmd,
        )
        btn.grid(row=row, column=2, pady=3, padx=(0, 8))

        badge = ctk.CTkLabel(
            parent,
            text="● 未连接",
            width=84,
            height=24,
            corner_radius=12,
            font=CTK_FONT_SMALL,
            text_color=CTK_COLORS["danger"],
            fg_color=CTK_COLORS["danger_bg"],
        )
        badge.grid(row=row, column=3, pady=3)
        return combo, btn, badge

    def set_theme_button_mode(self, mode: str):
        self._theme_mode = mode
        self.theme_button.configure(text="☀ 浅色" if mode == "dark" else "🌙 深色")

    def _handle_toggle_theme(self):
        if self.on_toggle_theme:
            self.on_toggle_theme()

    def _on_net_check_clicked(self):
        if self.on_network_check:
            self.on_network_check()

    def _on_guide_clicked(self):
        if self.on_open_guide:
            self.on_open_guide()

    def set_guide_alert(self, has_issue: bool, tooltip: str = ""):
        if has_issue:
            self.guide_link.configure(
                text="⚠ 接线指南",
                text_color=CTK_COLORS["warn"],
            )
        else:
            self.guide_link.configure(
                text="连接指南",
                text_color=CTK_COLORS["primary"],
            )
        if tooltip:
            self._set_tooltip(self.guide_link, tooltip)

    def set_status_text(self, text: str, tone: str = "muted"):
        color_map = {
            "ok": CTK_COLORS["success"],
            "warn": CTK_COLORS["warn"],
            "err": CTK_COLORS["danger"],
            "muted": CTK_COLORS["muted"],
        }
        self.status_label.configure(text=text, text_color=color_map.get(tone, CTK_COLORS["muted"]))

    def rescan_devices(self):
        if self.on_rescan:
            self.rescan_button.configure(state="disabled")
            self.set_status_text("扫描中...", "warn")
            for badge in (self.it8811_status, self.dmm6500_status, self.keysight_status):
                self._apply_badge(badge, "busy", "扫描中")
            self.on_rescan()

    def update_device_list(self, device_list, device_info, it8811_dev, dmm_dev, keysight_dev):
        self.device_info = device_info
        values = device_list if device_list else [""]
        self.it8811_resource.configure(values=values)
        self.dmm6500_resource.configure(values=values)
        self.keysight_resource.configure(values=values)
        if it8811_dev:
            self.it8811_resource.set(it8811_dev)
        if dmm_dev:
            self.dmm6500_resource.set(dmm_dev)
        if keysight_dev:
            self.keysight_resource.set(keysight_dev)

    def _set_tooltip(self, widget, text):
        if hasattr(widget, "_tooltip") and widget._tooltip:
            widget._tooltip.text = text
        else:
            widget._tooltip = ToolTip(widget, text)

    # ── IT8811 ──
    def connect_it8811(self):
        if self.controller.it8811_connected:
            self.disconnect_it8811()
            return
        if self.connecting_status["it8811"]:
            return
        selected = self.it8811_resource.get().strip()
        if not selected:
            messagebox.showwarning("警告", "请选择 IT8811 资源")
            return
        resource = self.device_info.get(selected, selected)
        self._set_connecting("it8811", True)
        self._apply_badge(self.it8811_status, "busy", "连接中")
        self.it8811_button.configure(state="disabled")

        def task():
            try:
                ok, msg = self.controller.connect_it8811(resource)
            except Exception as exc:
                ok, msg = False, str(exc)
            self.after(0, lambda: self._on_it8811_connect_result(ok, msg))

        threading.Thread(target=task, daemon=True).start()

    def _on_it8811_connect_result(self, success, msg):
        self._set_connecting("it8811", False)
        self.it8811_button.configure(state="normal")
        if success:
            self._apply_badge(self.it8811_status, "ok", "已连接")
            self.it8811_button.configure(text="断开")
            logging.info(msg)
        else:
            self._apply_badge(self.it8811_status, "err", "错误")
            self._set_tooltip(self.it8811_status, msg)
            logging.error(msg)
        if self.on_connect_status_change:
            self.on_connect_status_change("it8811", success)

    def disconnect_it8811(self):
        self._apply_badge(self.it8811_status, "busy", "断开中")

        def task():
            try:
                ok, msg = self.controller.disconnect_it8811()
            except Exception as exc:
                ok, msg = False, str(exc)
            self.after(0, lambda: self._on_it8811_disconnect_result(ok, msg))

        threading.Thread(target=task, daemon=True).start()

    def _on_it8811_disconnect_result(self, success, msg):
        if success:
            self._apply_badge(self.it8811_status, "err", "未连接")
            self.it8811_button.configure(text="连接")
            logging.info(msg)
        else:
            self._apply_badge(self.it8811_status, "ok", "已连接")
            messagebox.showerror("错误", msg)
            logging.error(msg)
        if self.on_connect_status_change:
            self.on_connect_status_change("it8811", not success)

    # ── DMM6500 ──
    def connect_dmm6500(self):
        if self.controller.dmm6500_connected:
            self.disconnect_dmm6500()
            return
        if self.connecting_status["dmm6500"]:
            return
        selected = self.dmm6500_resource.get().strip()
        if not selected:
            messagebox.showwarning("警告", "请选择 DMM6500 资源")
            return
        resource = self.device_info.get(selected, selected)
        self._set_connecting("dmm6500", True)
        self._apply_badge(self.dmm6500_status, "busy", "连接中")
        self.dmm6500_button.configure(state="disabled")

        def task():
            try:
                ok, msg = self.controller.connect_dmm6500(resource)
            except Exception as exc:
                ok, msg = False, str(exc)
            self.after(0, lambda: self._on_dmm_connect_result(ok, msg))

        threading.Thread(target=task, daemon=True).start()

    def _on_dmm_connect_result(self, success, msg):
        self._set_connecting("dmm6500", False)
        self.dmm6500_button.configure(state="normal")
        if success:
            self._apply_badge(self.dmm6500_status, "ok", "已连接")
            self.dmm6500_button.configure(text="断开")
            logging.info(msg)
        else:
            self._apply_badge(self.dmm6500_status, "err", "错误")
            self._set_tooltip(self.dmm6500_status, msg)
            logging.error(msg)
        if self.on_connect_status_change:
            self.on_connect_status_change("dmm6500", success)

    def disconnect_dmm6500(self):
        self._apply_badge(self.dmm6500_status, "busy", "断开中")

        def task():
            try:
                ok, msg = self.controller.disconnect_dmm6500()
            except Exception as exc:
                ok, msg = False, str(exc)
            self.after(0, lambda: self._on_dmm_disconnect_result(ok, msg))

        threading.Thread(target=task, daemon=True).start()

    def _on_dmm_disconnect_result(self, success, msg):
        if success:
            self._apply_badge(self.dmm6500_status, "err", "未连接")
            self.dmm6500_button.configure(text="连接")
            logging.info(msg)
        else:
            self._apply_badge(self.dmm6500_status, "ok", "已连接")
            messagebox.showerror("错误", msg)
            logging.error(msg)
        if self.on_connect_status_change:
            self.on_connect_status_change("dmm6500", not success)

    # ── Keysight 34461A ──
    def connect_keysight(self):
        if self.controller.keysight_34461a_connected:
            self.disconnect_keysight()
            return
        if self.connecting_status["keysight"]:
            return
        selected = self.keysight_resource.get().strip()
        if not selected:
            messagebox.showwarning("警告", "请选择 KEYSIGHT 资源")
            return
        resource = self.device_info.get(selected, selected)
        self._set_connecting("keysight", True)
        self._apply_badge(self.keysight_status, "busy", "连接中")
        self.keysight_button.configure(state="disabled")

        def task():
            try:
                ok, msg = self.controller.connect_keysight_34461a(resource)
            except Exception as exc:
                ok, msg = False, str(exc)
            self.after(0, lambda: self._on_keysight_connect_result(ok, msg))

        threading.Thread(target=task, daemon=True).start()

    def _on_keysight_connect_result(self, success, msg):
        self._set_connecting("keysight", False)
        self.keysight_button.configure(state="normal")
        if success:
            self._apply_badge(self.keysight_status, "ok", "已连接")
            self.keysight_button.configure(text="断开")
            logging.info(msg)
        else:
            self._apply_badge(self.keysight_status, "err", "错误")
            self._set_tooltip(self.keysight_status, msg)
            logging.error(msg)
        if self.on_connect_status_change:
            self.on_connect_status_change("keysight", success)

    def disconnect_keysight(self):
        self._apply_badge(self.keysight_status, "busy", "断开中")

        def task():
            try:
                ok, msg = self.controller.disconnect_keysight_34461a()
            except Exception as exc:
                ok, msg = False, str(exc)
            self.after(0, lambda: self._on_keysight_disconnect_result(ok, msg))

        threading.Thread(target=task, daemon=True).start()

    def _on_keysight_disconnect_result(self, success, msg):
        if success:
            self._apply_badge(self.keysight_status, "err", "未连接")
            self.keysight_button.configure(text="连接")
            logging.info(msg)
        else:
            self._apply_badge(self.keysight_status, "ok", "已连接")
            messagebox.showerror("错误", msg)
            logging.error(msg)
        if self.on_connect_status_change:
            self.on_connect_status_change("keysight", not success)

    def set_device_status(self, device_key, success, msg=""):
        status_map = {
            "it8811": ("it8811_status", "it8811_button", "it8811"),
            "dmm6500": ("dmm6500_status", "dmm6500_button", "dmm6500"),
            "keysight_34461a": ("keysight_status", "keysight_button", "keysight"),
        }
        cfg = status_map.get(device_key)
        if not cfg:
            return
        status_attr, button_attr, connecting_key = cfg
        badge = getattr(self, status_attr)
        button = getattr(self, button_attr)
        if success:
            self._apply_badge(badge, "ok", "已连接")
            button.configure(text="断开")
        else:
            self._apply_badge(badge, "err", "错误")
            self._set_tooltip(badge, msg)
        self._set_connecting(connecting_key, False)
        button.configure(state="normal")

    def on_scan_complete(self, success=True, message="扫描完成", show_guide_hint=None):
        self.rescan_button.configure(state="normal")
        self.set_status_text(message, "ok" if success else "err")
        if show_guide_hint is None:
            show_guide_hint = not success
        self.set_guide_alert(show_guide_hint, message if show_guide_hint else "")


class ToolTip:
    """简单悬停提示组件。"""

    def __init__(self, widget, text):
        self.widget = widget
        self.text = text
        self.tip_window = None
        widget.bind("<Enter>", self.show, add="+")
        widget.bind("<Leave>", self.hide, add="+")
        widget.bind("<ButtonPress>", self.hide, add="+")

    def show(self, event=None):
        if self.tip_window or not self.text:
            return
        x = self.widget.winfo_rootx() + 18
        y = self.widget.winfo_rooty() + 26
        self.tip_window = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        tk.Label(
            tw,
            text=self.text,
            justify=tk.LEFT,
            background="#1E293B",
            foreground="#F8FAFC",
            relief=tk.SOLID,
            borderwidth=1,
            padx=8,
            pady=4,
            wraplength=300,
        ).pack()

    def hide(self, event=None):
        if self.tip_window:
            self.tip_window.destroy()
            self.tip_window = None
