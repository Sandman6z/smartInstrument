"""顶部 4 格实时 KPI 读数条（开路电压 / 负载电压 / 电流 / 实时功率）。"""
from __future__ import annotations

import customtkinter as ctk

from ..theme import CTK_COLORS, CTK_FONT_KPI, CTK_FONT_SMALL


class KPIBar(ctk.CTkFrame):
    """圆角 4 格 KPI 仪表卡片。"""

    def __init__(self, master):
        super().__init__(master, fg_color="transparent")
        self.grid_columnconfigure((0, 1, 2, 3), weight=1, uniform="kpi")

        self._ocv_label = self._create_card(0, "开路电压 OCV", "V")
        self._volt_label = self._create_card(1, "当前负载电压", "V")
        self._curr_label = self._create_card(2, "当前电流", "μA")
        self._power_label = self._create_card(3, "实时功率", "μW")

    def _create_card(self, col: int, title: str, unit: str) -> ctk.CTkLabel:
        padx = (0, 6) if col == 0 else ((6, 0) if col == 3 else (6, 6))
        card = ctk.CTkFrame(
            self,
            fg_color=CTK_COLORS["surface"],
            border_color=CTK_COLORS["border"],
            border_width=1,
            corner_radius=12,
        )
        card.grid(row=0, column=col, sticky="ew", padx=padx)

        ctk.CTkLabel(
            card,
            text=title,
            font=CTK_FONT_SMALL,
            text_color=CTK_COLORS["muted"],
            anchor="w",
        ).pack(fill="x", padx=14, pady=(10, 0))

        value_row = ctk.CTkFrame(card, fg_color="transparent")
        value_row.pack(fill="x", padx=14, pady=(2, 10))

        val_label = ctk.CTkLabel(
            value_row,
            text="—",
            font=CTK_FONT_KPI,
            text_color=CTK_COLORS["metric"],
        )
        val_label.pack(side="left")

        ctk.CTkLabel(
            value_row,
            text=unit,
            font=CTK_FONT_SMALL,
            text_color=CTK_COLORS["muted"],
        ).pack(side="left", padx=(6, 0), pady=(6, 0))

        return val_label

    def update_ocv(self, voltage: str | float) -> None:
        try:
            text = f"{float(voltage):.4f}"
        except (ValueError, TypeError):
            text = str(voltage) if voltage else "—"
        self._ocv_label.configure(text=text)

    def update_measurement(self, voltage: str | float, current_ua: str | float) -> None:
        v_num = None
        i_num = None
        try:
            v_num = float(voltage)
            self._volt_label.configure(text=f"{v_num:.4f}")
        except (ValueError, TypeError):
            self._volt_label.configure(text=str(voltage) if voltage else "—")

        try:
            i_num = float(current_ua)
            self._curr_label.configure(text=f"{i_num:.2f}")
        except (ValueError, TypeError):
            self._curr_label.configure(text=str(current_ua) if current_ua else "—")

        if v_num is not None and i_num is not None:
            self._power_label.configure(text=f"{v_num * i_num:.1f}")

    def reset(self) -> None:
        for lbl in (self._ocv_label, self._volt_label, self._curr_label, self._power_label):
            lbl.configure(text="—")
