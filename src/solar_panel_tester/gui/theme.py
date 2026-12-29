"""统一现代双主题（A. 深色仪器风 + B. 极简现代浅色风，支持一键深浅切换）。

CustomTkinter 组件使用 `(light_color, dark_color)` 双色元组，
调用 `ctk.set_appearance_mode("dark" | "light")` 即可零闪烁切换全部圆角组件；
原生 `ttk.Treeview` 与 `tk.Menu` 通过 `apply_treeview_theme(mode)` 同步刷新。
"""
from __future__ import annotations

import json
import logging
import os
import tkinter as tk
from pathlib import Path
from tkinter import ttk

import customtkinter as ctk

from ..config import Config

# (light, dark) 双色元组 — 分别对应原型 B（极简浅色）与原型 A（深色仪器风）
CTK_COLORS = {
    "bg": ("#F3F5F8", "#11161D"),
    "surface": ("#FFFFFF", "#1A222C"),
    "surface_alt": ("#F8FAFC", "#212B38"),
    "border": ("#E2E8F0", "#2B3848"),
    "text": ("#0F172A", "#E6EDF3"),
    "muted": ("#64748B", "#8B9BB0"),
    "primary": ("#2563EB", "#2F81F7"),
    "primary_hover": ("#1D4ED8", "#3B8DFF"),
    "primary_soft": ("#EFF6FF", "#1E3A5F"),
    "btn_sec": ("#F8FAFC", "#25303F"),
    "btn_sec_hover": ("#E2E8F0", "#2E3C4F"),
    "btn_sec_border": ("#CBD5E1", "#364559"),
    "input_bg": ("#FFFFFF", "#0F141A"),
    "success": ("#16A34A", "#3FB950"),
    "success_bg": ("#F0FDF4", "#162C22"),
    "warn": ("#B45309", "#D29922"),
    "warn_bg": ("#FEF3C7", "#2F2612"),
    "danger": ("#B91C1C", "#F85149"),
    "danger_bg": ("#FEF2F2", "#311819"),
    "metric": ("#0F172A", "#3FB950"),
    "table_head": ("#F8FAFC", "#151C24"),
    "table_alt": ("#F1F5F9", "#1D2631"),
}

# 保留单色字典兼容传统 ttk 对话框（FeishuDialog / AboutDialog / ConnectionGuide）
COLORS = {
    "bg": "#F4F6F9",
    "surface": "#FFFFFF",
    "surface_alt": "#F1F5F9",
    "border": "#CBD5E1",
    "text": "#0F172A",
    "muted": "#64748B",
    "primary": "#2563EB",
    "primary_hover": "#1D4ED8",
    "primary_soft": "#DBEAFE",
    "danger": "#B91C1C",
    "danger_bg": "#FEF2F2",
    "danger_border": "#FECACA",
    "warn": "#B45309",
    "success": "#15803D",
}

FONT_FAMILY = "Microsoft YaHei UI"
FONT_UI = (FONT_FAMILY, 9)
FONT_UI_BOLD = (FONT_FAMILY, 9, "bold")
FONT_MONO = ("Consolas", 9)

CTK_FONT_UI = (FONT_FAMILY, 12)
CTK_FONT_BOLD = (FONT_FAMILY, 12, "bold")
CTK_FONT_TITLE = (FONT_FAMILY, 13, "bold")
CTK_FONT_SMALL = (FONT_FAMILY, 11)
CTK_FONT_MONO = ("Consolas", 12)
CTK_FONT_KPI = ("Consolas", 22, "bold")

PRIMARY_BTN = {
    "bg": COLORS["primary"],
    "fg": "#FFFFFF",
    "activebackground": COLORS["primary_hover"],
    "activeforeground": "#FFFFFF",
    "relief": tk.FLAT,
    "bd": 0,
    "cursor": "hand2",
    "font": FONT_UI_BOLD,
}

DANGER_OUTLINE_BTN = {
    "bg": COLORS["danger_bg"],
    "fg": COLORS["danger"],
    "activebackground": "#FEE2E2",
    "activeforeground": "#991B1B",
    "highlightbackground": COLORS["danger_border"],
    "highlightthickness": 1,
    "relief": tk.FLAT,
    "bd": 0,
    "cursor": "hand2",
    "font": FONT_UI_BOLD,
}

WARN_BTN = {
    "bg": "#FEF3C7",
    "fg": COLORS["warn"],
    "activebackground": "#FDE68A",
    "activeforeground": "#92400E",
    "highlightbackground": "#FCD34D",
    "highlightthickness": 1,
    "relief": tk.FLAT,
    "bd": 0,
    "cursor": "hand2",
    "font": FONT_UI_BOLD,
}


def get_ui_settings_path() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        base_dir = Path(local_app_data) / Config.APP_ID
    else:
        base_dir = Path.home() / ".config" / Config.APP_ID
    return base_dir / "ui_settings.json"


def load_theme_mode(default: str = "dark") -> str:
    """读取用户保存的主题模式（'dark' 或 'light'）。"""
    path = get_ui_settings_path()
    if not path.exists():
        return default
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        mode = str(data.get("theme_mode", default)).lower()
        return mode if mode in ("dark", "light") else default
    except Exception as exc:
        logging.warning("读取主题偏好失败，使用默认值: %s", exc)
        return default


def save_theme_mode(mode: str) -> None:
    """保存用户选择的主题模式到本地。"""
    normalized = "light" if str(mode).lower() == "light" else "dark"
    try:
        path = get_ui_settings_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"theme_mode": normalized}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception as exc:
        logging.warning("保存主题偏好失败: %s", exc)


def pick(key: str, mode: str) -> str:
    """根据当前主题模式返回 CTK_COLORS 中对应的单色 hex。"""
    light, dark = CTK_COLORS[key]
    return light if str(mode).lower() == "light" else dark


def apply_treeview_theme(root: tk.Misc, mode: str) -> None:
    """同步 ttk.Treeview / ttk.Scrollbar 颜色到当前深浅主题。"""
    is_light = str(mode).lower() == "light"
    idx = 0 if is_light else 1

    bg = CTK_COLORS["surface"][idx]
    head_bg = CTK_COLORS["table_head"][idx]
    border = CTK_COLORS["border"][idx]
    text = CTK_COLORS["text"][idx]
    muted = CTK_COLORS["muted"][idx]
    sel_bg = CTK_COLORS["primary_soft"][idx]

    style = ttk.Style(root)
    style.configure(
        "DataPanel.Treeview",
        background=bg,
        foreground=text,
        fieldbackground=bg,
        bordercolor=border,
        lightcolor=border,
        darkcolor=border,
        borderwidth=0,
        rowheight=30,
        font=("Consolas", 10),
    )
    style.configure(
        "DataPanel.Treeview.Heading",
        background=head_bg,
        foreground=muted,
        bordercolor=border,
        relief=tk.FLAT,
        font=(FONT_FAMILY, 9, "bold"),
        padding=(8, 6),
    )
    style.map(
        "DataPanel.Treeview",
        background=[("selected", sel_bg)],
        foreground=[("selected", text)],
    )
    style.map(
        "DataPanel.Treeview.Heading",
        background=[("active", CTK_COLORS["btn_sec_hover"][idx])],
    )


def apply_theme(root: tk.Misc, mode: str | None = None) -> ttk.Style:
    """初始化 CustomTkinter 外观模式与 ttk 样式（兼容普通 tk.Tk 窗口）。"""
    resolved = mode or load_theme_mode()
    ctk.set_appearance_mode(resolved)
    ctk.set_default_color_theme("blue")

    style = ttk.Style(root)
    style.theme_use("clam")

    # 兼容传统弹窗（FeishuDialog / AboutDialog / ConnectionGuide）
    style.configure(".", font=FONT_UI, background=COLORS["surface"], foreground=COLORS["text"])
    style.configure("TFrame", background=COLORS["surface"])
    style.configure("App.TFrame", background=COLORS["bg"])
    style.configure(
        "TLabelframe",
        background=COLORS["surface"],
        bordercolor=COLORS["border"],
        lightcolor=COLORS["border"],
        darkcolor=COLORS["border"],
        borderwidth=1,
        relief=tk.SOLID,
    )
    style.configure(
        "TLabelframe.Label",
        background=COLORS["surface"],
        foreground="#1E293B",
        font=FONT_UI_BOLD,
    )
    style.configure("TLabel", background=COLORS["surface"], foreground=COLORS["text"], font=FONT_UI)
    style.configure("TCheckbutton", background=COLORS["surface"], foreground=COLORS["text"], font=FONT_UI)
    style.map("TCheckbutton", background=[("active", COLORS["surface"])])
    style.configure(
        "TButton",
        background=COLORS["surface_alt"],
        foreground="#1E293B",
        bordercolor=COLORS["border"],
        padding=(12, 5),
        relief=tk.FLAT,
        font=FONT_UI,
    )
    style.map(
        "TButton",
        background=[("active", "#E2E8F0"), ("pressed", "#CBD5E1"), ("disabled", "#F8FAFC")],
        foreground=[("disabled", "#94A3B8")],
    )
    style.configure(
        "Accent.TButton",
        background=COLORS["primary"],
        foreground="#FFFFFF",
        bordercolor=COLORS["primary"],
        padding=(18, 7),
        font=FONT_UI_BOLD,
    )
    style.map(
        "Accent.TButton",
        background=[("active", COLORS["primary_hover"]), ("disabled", "#CBD5E1")],
        foreground=[("disabled", "#FFFFFF")],
    )
    style.configure(
        "TEntry",
        fieldbackground="#FFFFFF",
        foreground=COLORS["text"],
        bordercolor=COLORS["border"],
        padding=(5, 3),
    )
    style.map("TEntry", bordercolor=[("focus", COLORS["primary"])])
    style.configure(
        "TCombobox",
        fieldbackground="#FFFFFF",
        background=COLORS["surface_alt"],
        foreground=COLORS["text"],
        bordercolor=COLORS["border"],
        arrowcolor="#475569",
        padding=(5, 3),
    )
    style.map("TCombobox", bordercolor=[("focus", COLORS["primary"])])
    style.configure("TSeparator", background=COLORS["border"])

    apply_treeview_theme(root, resolved)
    return style
