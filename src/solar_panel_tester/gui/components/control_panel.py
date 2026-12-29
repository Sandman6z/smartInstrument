"""现代化圆角 IT8811 手动控制子面板（受「手动模式」开关隔离保护）。"""
from __future__ import annotations

import logging
import threading
import tkinter as tk
from tkinter import messagebox

import customtkinter as ctk

from ...config import Config
from ..theme import CTK_COLORS, CTK_FONT_MONO, CTK_FONT_SMALL, CTK_FONT_UI


class ControlPanel(ctk.CTkFrame):
    ACTION_BTN_WIDTH = 116

    def __init__(self, master, controller, text="IT8811 手动控制（点击「手动模式」启用）"):
        super().__init__(
            master,
            fg_color=CTK_COLORS["surface_alt"],
            border_color=CTK_COLORS["border"],
            border_width=1,
            corner_radius=10,
        )
        self.controller = controller
        self.output_state = "OFF"
        self.current_mode = "CC"
        self._controls_enabled = False
        self._output_state_callback = None

        self.create_widgets(text)
        self.disable_controls()

    def create_widgets(self, title_text: str):
        inner = ctk.CTkFrame(self, fg_color="transparent")
        inner.pack(fill="x", padx=12, pady=10)

        # 标题 + 当前阻值读数
        hdr = ctk.CTkFrame(inner, fg_color="transparent")
        hdr.pack(fill="x", pady=(0, 6))
        self.title_label = ctk.CTkLabel(
            hdr,
            text=title_text,
            font=CTK_FONT_SMALL,
            text_color=CTK_COLORS["muted"],
            anchor="w",
        )
        self.title_label.pack(side="left")

        self.res_readout = ctk.CTkLabel(
            hdr,
            text="7500 Ω",
            font=CTK_FONT_MONO,
            text_color=CTK_COLORS["text"],
        )
        self.res_readout.pack(side="right")

        # 阻值输入 + 滑块 + 设置电阻（右对齐，与下方手动触发对齐）
        value_frame = ctk.CTkFrame(inner, fg_color="transparent")
        value_frame.pack(fill="x", pady=(0, 8))

        self.value_str = tk.StringVar(value="7500")
        self.value_entry = ctk.CTkEntry(
            value_frame,
            width=82,
            height=30,
            corner_radius=8,
            font=CTK_FONT_MONO,
            textvariable=self.value_str,
            fg_color=CTK_COLORS["input_bg"],
            border_color=CTK_COLORS["border"],
            text_color=CTK_COLORS["text"],
        )
        self.value_entry.pack(side="left", padx=(0, 10))
        self.value_entry.bind("<KeyRelease>", self.on_entry_change)
        self.value_entry.bind("<Return>", lambda _e: self.set_value())

        self.value_var = tk.DoubleVar(value=7500.0)
        self.value_scale = ctk.CTkSlider(
            value_frame,
            from_=100,
            to=7500,
            number_of_steps=74,
            variable=self.value_var,
            command=self.update_entry_from_scale,
            progress_color=CTK_COLORS["primary"],
            button_color=CTK_COLORS["primary"],
            button_hover_color=CTK_COLORS["primary_hover"],
        )
        self.value_scale.pack(side="left", fill="x", expand=True, padx=(0, 10))
        self.value_scale.bind("<ButtonRelease-1>", lambda _e: self.set_value())
        self.value_scale.bind("<MouseWheel>", self.on_mouse_wheel)

        self.set_button = ctk.CTkButton(
            value_frame,
            text="设置电阻",
            width=self.ACTION_BTN_WIDTH,
            height=30,
            corner_radius=8,
            font=CTK_FONT_SMALL,
            fg_color=CTK_COLORS["btn_sec"],
            hover_color=CTK_COLORS["btn_sec_hover"],
            text_color=CTK_COLORS["text"],
            border_color=CTK_COLORS["btn_sec_border"],
            border_width=1,
            command=self.set_value,
        )
        self.set_button.pack(side="right")

        # 开关行（右侧留给 MainWindow 放入同宽「手动触发采集」按钮）
        self.switch_frame = ctk.CTkFrame(inner, fg_color="transparent")
        self.switch_frame.pack(fill="x")

        ctk.CTkLabel(
            self.switch_frame,
            text="输入状态",
            font=CTK_FONT_UI,
            text_color=CTK_COLORS["muted"],
        ).pack(side="left", padx=(0, 10))

        self.output_var = tk.BooleanVar(value=False)
        self.output_switch = ctk.CTkSwitch(
            self.switch_frame,
            text="OFF",
            font=CTK_FONT_MONO,
            variable=self.output_var,
            command=self.toggle_output,
            progress_color=CTK_COLORS["success"],
            text_color=CTK_COLORS["text"],
        )
        self.output_switch.pack(side="left")

    def set_title(self, text: str, active: bool = False):
        self.title_label.configure(
            text=text,
            text_color=CTK_COLORS["text"] if active else CTK_COLORS["muted"],
        )

    def enable_controls(self, ensure_mode=False):
        was_enabled = self._controls_enabled
        self._controls_enabled = True
        self.value_entry.configure(state="normal")
        self.value_scale.configure(state="normal")
        self.set_button.configure(state="normal")
        self.output_switch.configure(state="normal")

        if ensure_mode or not was_enabled:
            def init_mode():
                try:
                    ok, msg = self.controller.set_load_mode("CR")
                    if ok:
                        self.current_mode = "CR"
                        logging.info("控制面板已确保 CR 模式: %s", msg)
                    else:
                        logging.warning("控制面板设置 CR 模式失败: %s", msg)
                except Exception as exc:
                    logging.error("控制面板模式设置异常: %s", exc)

            threading.Thread(target=init_mode, daemon=True).start()

    def disable_controls(self):
        self._controls_enabled = False
        self.value_entry.configure(state="disabled")
        self.value_scale.configure(state="disabled")
        self.set_button.configure(state="disabled")
        self.output_switch.configure(state="disabled")

    def on_mouse_wheel(self, event):
        if not self._controls_enabled:
            return
        step = Config.RESISTANCE_STEP if event.delta > 0 else -Config.RESISTANCE_STEP
        new_val = max(100, min(7500, self.value_var.get() + step))
        self.value_var.set(new_val)
        self.update_entry_from_scale(new_val)
        if hasattr(self, "_debounce_timer") and self._debounce_timer:
            self.after_cancel(self._debounce_timer)
        self._debounce_timer = self.after(100, self.set_value)

    def on_entry_change(self, _event=None):
        try:
            val = float(self.value_entry.get())
            if 100 <= val <= 7500:
                self.value_var.set(val)
                self.res_readout.configure(text=f"{int(val)} Ω")
        except ValueError:
            pass

    def update_entry_from_scale(self, value):
        val = int(round(float(value)))
        self.value_str.set(str(val))
        self.res_readout.configure(text=f"{val} Ω")

    def set_value(self):
        try:
            val_str = self.value_entry.get()
            val = float(val_str)
            if not (100 <= val <= 7500):
                messagebox.showerror("错误", "电阻值必须在 100-7500Ω 之间")
                return

            def task():
                try:
                    ok, msg = self.controller.set_resistance(val_str)
                    self.after(
                        0,
                        lambda: logging.info(msg) if ok else messagebox.showerror("错误", msg),
                    )
                except Exception as exc:
                    self.after(0, lambda e=str(exc): messagebox.showerror("错误", e))

            threading.Thread(target=task, daemon=True).start()
        except ValueError:
            messagebox.showerror("错误", "请输入有效的数字")

    def set_output_state_callback(self, callback):
        self._output_state_callback = callback

    def update_value_display(self, resistance):
        val = int(float(resistance))
        self.value_str.set(str(val))
        self.value_var.set(float(val))
        self.res_readout.configure(text=f"{val} Ω")

    def sync_output_ui(self, is_on: bool):
        state = "ON" if is_on else "OFF"
        self.output_state = state
        self.output_var.set(is_on)
        self.output_switch.configure(text=state)

    def toggle_output(self):
        target_state = "ON" if self.output_var.get() else "OFF"
        self.output_switch.configure(text=target_state)

        def task():
            try:
                ok, msg = self.controller.toggle_output(target_state)
            except Exception as exc:
                ok, msg = False, str(exc)
            self.after(0, lambda: self._on_toggle_result(ok, msg, target_state))

        threading.Thread(target=task, daemon=True).start()

    def _on_toggle_result(self, success, msg, target_state):
        if success:
            self.output_state = target_state
            logging.info(msg)
            self.output_switch.configure(text=target_state)
            self.output_var.set(target_state == "ON")
            if self._output_state_callback:
                self._output_state_callback(target_state == "ON")
        else:
            logging.error(msg)
            messagebox.showerror("错误", msg)
            revert = "OFF" if target_state == "ON" else "ON"
            self.output_state = revert
            self.output_switch.configure(text=revert)
            self.output_var.set(revert == "ON")
