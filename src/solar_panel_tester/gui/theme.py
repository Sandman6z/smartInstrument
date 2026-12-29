"""统一浅色仪器面板主题（清爽低饱和 Slate + Lab Blue，避免大红大紫与原生灰框）。"""
import tkinter as tk
from tkinter import ttk

COLORS = {
    "bg": "#F4F6F9",          # 窗口底色（柔和冷灰白）
    "surface": "#FFFFFF",     # 卡片/面板底色
    "surface_alt": "#F1F5F9", # 表头/次级底色
    "border": "#CBD5E1",      # 细腻边框线
    "text": "#0F172A",        # 主文字（深石板）
    "muted": "#64748B",       # 辅助文字
    "primary": "#2563EB",     # 主强调色（冷静实验室蓝）
    "primary_hover": "#1D4ED8",
    "primary_soft": "#DBEAFE",
    "danger": "#B91C1C",      # 克制危险色（暗绯红，用于急停/断载）
    "danger_bg": "#FEF2F2",
    "danger_border": "#FECACA",
    "warn": "#B45309",        # 柔和琥珀
    "success": "#15803D",     # 柔和森绿
}

FONT_UI = ("Microsoft YaHei UI", 9)
FONT_UI_BOLD = ("Microsoft YaHei UI", 9, "bold")
FONT_MONO = ("Consolas", 9)

# tk.Button 统一样式字典（供主操作、危险操作按钮使用）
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


def apply_theme(root: tk.Tk) -> ttk.Style:
    """将统一主题应用到 Tk 根窗口及所有 ttk 组件。"""
    root.configure(bg=COLORS["bg"])
    style = ttk.Style(root)
    style.theme_use("clam")

    # 全局基础
    style.configure(".", font=FONT_UI, background=COLORS["surface"], foreground=COLORS["text"])
    style.configure("TFrame", background=COLORS["surface"])
    style.configure("App.TFrame", background=COLORS["bg"])

    # 卡片式 LabelFrame（白底 + 1px 浅灰细边）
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

    # 按钮（扁平柔和）
    style.configure(
        "TButton",
        background=COLORS["surface_alt"],
        foreground="#1E293B",
        bordercolor=COLORS["border"],
        lightcolor=COLORS["surface_alt"],
        darkcolor=COLORS["surface_alt"],
        padding=(12, 5),
        relief=tk.FLAT,
        font=FONT_UI,
    )
    style.map(
        "TButton",
        background=[("active", "#E2E8F0"), ("pressed", "#CBD5E1"), ("disabled", "#F8FAFC")],
        foreground=[("disabled", "#94A3B8")],
        bordercolor=[("active", "#94A3B8")],
    )

    # 主强调 ttk 按钮（如「手动触发」）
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

    # 输入框 / 下拉框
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

    # 表格
    style.configure(
        "Treeview",
        background="#FFFFFF",
        foreground=COLORS["text"],
        fieldbackground="#FFFFFF",
        bordercolor=COLORS["border"],
        rowheight=26,
        font=FONT_MONO,
    )
    style.configure(
        "Treeview.Heading",
        background=COLORS["surface_alt"],
        foreground="#334155",
        bordercolor=COLORS["border"],
        font=FONT_UI_BOLD,
        padding=(6, 5),
    )
    style.map("Treeview", background=[("selected", COLORS["primary_soft"])], foreground=[("selected", COLORS["text"])])
    style.map("Treeview.Heading", background=[("active", "#E2E8F0")])

    # 分隔线 & 标签页
    style.configure("TSeparator", background=COLORS["border"])
    style.configure("TNotebook", background=COLORS["bg"], bordercolor=COLORS["border"])
    style.configure("TNotebook.Tab", background=COLORS["surface_alt"], foreground="#334155", padding=(12, 5), font=FONT_UI)
    style.map("TNotebook.Tab", background=[("selected", COLORS["surface"])], foreground=[("selected", COLORS["primary"])])

    # 滑动条
    style.configure("TScale", background=COLORS["surface"], troughcolor="#E2E8F0")

    return style
