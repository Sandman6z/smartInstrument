"""关于本软件弹窗 — Solar Panel Tester（太阳能板自动化测试工具）。"""
import os
import platform
import subprocess
import sys
import tkinter as tk
from tkinter import ttk
import webbrowser

from ... import __version__

REPO_URL = "https://github.com/Sandman6z/smartInstrument"


def _get_pyvisa_version() -> str:
    try:
        import pyvisa
        return getattr(pyvisa, "__version__", "unknown")
    except Exception:
        return "未安装"


class AboutDialog(tk.Toplevel):
    """「关于本软件」对话框。"""

    def __init__(self, parent):
        super().__init__(parent)
        self.title("关于 — Solar Panel Tester")
        self.geometry("600x400")
        self.minsize(560, 360)
        self.resizable(False, False)
        self.transient(parent)

        container = ttk.Frame(self, padding="18")
        container.pack(fill=tk.BOTH, expand=True)

        tk.Label(
            container,
            text="Solar Panel Tester",
            font=("Microsoft YaHei UI", 16, "bold"),
            foreground="#0F172A",
            anchor="w",
        ).pack(fill=tk.X)
        tk.Label(
            container,
            text="太阳能板自动化测试工具（I-V / 功率特性扫阻采集）",
            font=("Microsoft YaHei UI", 9),
            foreground="#475569",
            anchor="w",
        ).pack(fill=tk.X, pady=(2, 12))

        info_rows = [
            ("软件版本", f"v{__version__}"),
            ("测试模式", "CR 恒阻扫阻（100–7500 Ω，步进 100 Ω，功率差 > 20 W 自动记录）"),
            ("连接方式", "局域网同网段自动发现（5025 / 111 端口）+ USB 直连，含本机网络自检"),
            ("支持仪器", "ITECH IT8811 · Keithley DMM6500 · Keysight 34461A"),
            ("运行环境", f"Python {sys.version.split()[0]} · PyVISA {_get_pyvisa_version()} · {platform.system()} {platform.release()}"),
            ("开源许可", "GNU General Public License v3.0 (GPL-3.0)"),
        ]

        grid = ttk.Frame(container)
        grid.pack(fill=tk.X, pady=(0, 12))
        for r, (label, val) in enumerate(info_rows):
            tk.Label(
                grid, text=f"{label}：", width=10, anchor="nw",
                font=("Microsoft YaHei UI", 9, "bold"), foreground="#334155",
            ).grid(row=r, column=0, sticky="nw", pady=4)
            tk.Label(
                grid, text=val, anchor="w", justify=tk.LEFT, wraplength=440,
                font=("Microsoft YaHei UI", 9), foreground="#0F172A",
            ).grid(row=r, column=1, sticky="w", pady=4)

        ttk.Separator(container, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=8)

        link_row = ttk.Frame(container)
        link_row.pack(fill=tk.X, pady=4)
        tk.Label(
            link_row, text="GitHub 仓库：",
            font=("Microsoft YaHei UI", 9, "bold"), foreground="#334155",
        ).pack(side=tk.LEFT)
        repo_link = tk.Label(
            link_row, text=REPO_URL,
            font=("Microsoft YaHei UI", 9, "underline"),
            foreground="#2563EB", cursor="hand2",
        )
        repo_link.pack(side=tk.LEFT, padx=(4, 0))
        repo_link.bind("<Button-1>", lambda e: webbrowser.open(REPO_URL))

        btn_bar = ttk.Frame(container)
        btn_bar.pack(fill=tk.X, side=tk.BOTTOM, pady=(12, 0))
        ttk.Button(btn_bar, text="打开日志目录 (logs/)", command=self._open_logs_dir).pack(side=tk.LEFT)
        ttk.Button(btn_bar, text="关闭", command=self.destroy).pack(side=tk.RIGHT)

    @staticmethod
    def _open_logs_dir():
        log_dir = os.path.abspath("logs")
        os.makedirs(log_dir, exist_ok=True)
        if sys.platform.startswith("win"):
            os.startfile(log_dir)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", log_dir])
        else:
            subprocess.Popen(["xdg-open", log_dir])
