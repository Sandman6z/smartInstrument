"""图形化连接与组网指南弹窗（素描/经典设备外形 + 动态连线示意 + 精简网络自检）。"""
import tkinter as tk
from tkinter import ttk
import threading

from ...connection.diagnostics import NetworkReport, check_local_network


class ConnectionGuideDialog(tk.Toplevel):
    """带经典仪器外形素描、动态数据流与本机网络自检的连接帮助窗口。"""

    def __init__(
        self,
        parent,
        controller=None,
        network_report: NetworkReport = None,
        dut_kind: str = "battery",   # "battery" | "solar"
        wiring_hint: str = "最少 3 台仪器：网线接同一交换机，IT8811 用 USB 接电脑",
        on_rescan=None,
    ):
        super().__init__(parent)
        self.title("连接与组网指南")
        self.geometry("780x540")
        self.minsize(740, 480)
        self.transient(parent)

        self.controller = controller
        self.network_report = network_report
        self.dut_kind = dut_kind
        self.wiring_hint = wiring_hint
        self.on_rescan = on_rescan
        self._anim_after_id = None
        self._anim_phase = 0.0
        self._dots = []
        self._switch_leds = []

        self._build_ui()
        self._draw_topology()
        self._render_network_report(self.network_report)
        if self.network_report is None:
            self.refresh_network_check()

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._animate()

    def _build_ui(self):
        container = ttk.Frame(self, padding="10")
        container.pack(fill=tk.BOTH, expand=True)

        # 1. 顶部图形化拓扑（主角区域）
        self.canvas = tk.Canvas(
            container, width=740, height=300, background="#FAFBFD",
            highlightthickness=1, highlightbackground="#CBD5E1",
        )
        self.canvas.pack(fill=tk.X)

        # 一行极简图例 + 一句话提示
        hint_bar = ttk.Frame(container, padding=(2, 6, 2, 6))
        hint_bar.pack(fill=tk.X)
        tk.Label(
            hint_bar, text=self.wiring_hint,
            font=("Microsoft YaHei UI", 9, "bold"), foreground="#1E293B",
        ).pack(side=tk.LEFT)
        tk.Label(
            hint_bar,
            text="━━ 网线   ━━ USB   ┄┄ 测压/测流",
            font=("Microsoft YaHei UI", 8), foreground="#64748B",
        ).pack(side=tk.RIGHT)

        # 2. 精简本机网络自检区
        net_frame = ttk.LabelFrame(container, text="本机网络自检", padding="6")
        net_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 8))

        self.report_text = tk.Text(
            net_frame, height=6, wrap=tk.WORD, state=tk.DISABLED,
            font=("Consolas", 9), background="#FFFFFF", relief=tk.FLAT,
        )
        scroll = ttk.Scrollbar(net_frame, orient=tk.VERTICAL, command=self.report_text.yview)
        self.report_text.configure(yscrollcommand=scroll.set)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.report_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.report_text.tag_config("ok", foreground="#15803D")
        self.report_text.tag_config("warn", foreground="#B45309")
        self.report_text.tag_config("err", foreground="#B91C1C")
        self.report_text.tag_config("muted", foreground="#64748B")
        self.report_text.tag_config("bold", font=("Microsoft YaHei UI", 9, "bold"))

        # 3. 底部按钮
        btn_bar = ttk.Frame(container)
        btn_bar.pack(fill=tk.X)
        self.check_btn = ttk.Button(btn_bar, text="重新检查网络", command=self.refresh_network_check)
        self.check_btn.pack(side=tk.LEFT, padx=(0, 6))
        if self.on_rescan:
            ttk.Button(btn_bar, text="重新扫描设备", command=self._rescan_and_update).pack(side=tk.LEFT)
        ttk.Button(btn_bar, text="关闭", command=self._on_close).pack(side=tk.RIGHT)

    # ── 状态配色 ──

    def _device_status(self, key):
        if not self.controller:
            return None
        return {
            "it8811": bool(getattr(self.controller, "it8811_connected", False)),
            "dmm6500": bool(getattr(self.controller, "dmm6500_connected", False)),
            "keysight_34461a": bool(getattr(self.controller, "keysight_34461a_connected", False)),
        }.get(key)

    @staticmethod
    def _theme(state):
        """返回 (机身底色, 轮廓色, LED色)。"""
        if state is True:
            return "#F0FDF4", "#15803D", "#22C55E"
        if state is False:
            return "#FEF2F2", "#B91C1C", "#EF4444"
        if state == "warn":
            return "#FFFBEB", "#B45309", "#F59E0B"
        return "#F1F5F9", "#334155", "#94A3B8"

    def _status_badge(self, x, y, state):
        _, outline, led = self._theme(state)
        self.canvas.create_oval(x - 4.5, y - 4.5, x + 4.5, y + 4.5, fill=led, outline="#FFFFFF", width=1)

    # ── 经典硬件外形素描 ──

    def _draw_laptop(self, cx, cy, state):
        c = self.canvas
        body, line, _ = self._theme(state)
        # 屏幕外框
        c.create_rectangle(cx - 46, cy - 36, cx + 46, cy + 12, fill=body, outline=line, width=2)
        c.create_rectangle(cx - 39, cy - 29, cx + 39, cy + 5, fill="#FFFFFF", outline=line, width=1)
        # 屏幕内简洁窗口线条
        c.create_line(cx - 39, cy - 22, cx + 39, cy - 22, fill=line, width=1)
        c.create_rectangle(cx - 32, cy - 16, cx - 2, cy - 2, outline="#94A3B8", width=1)
        c.create_line(cx + 6, cy - 14, cx + 30, cy - 14, fill="#94A3B8", width=1)
        c.create_line(cx + 6, cy - 8, cx + 26, cy - 8, fill="#94A3B8", width=1)
        c.create_line(cx + 6, cy - 2, cx + 32, cy - 2, fill="#94A3B8", width=1)
        # 键盘底座（梯形）
        c.create_polygon(
            cx - 46, cy + 13, cx + 46, cy + 13,
            cx + 58, cy + 28, cx - 58, cy + 28,
            fill=body, outline=line, width=2,
        )
        # 键盘纹理与触控板
        c.create_line(cx - 38, cy + 18, cx + 38, cy + 18, fill="#94A3B8", width=1, dash=(3, 2))
        c.create_line(cx - 42, cy + 22, cx + 42, cy + 22, fill="#94A3B8", width=1, dash=(3, 2))
        c.create_rectangle(cx - 10, cy + 24, cx + 10, cy + 27, outline=line, width=1)
        self._status_badge(cx + 38, cy - 29, state)
        c.create_text(cx, cy + 41, text="本机电脑", font=("Microsoft YaHei UI", 9, "bold"), fill="#0F172A")

    def _draw_switch(self, cx, cy):
        c = self.canvas
        body, line = "#EEF2FF", "#3730A3"
        # 扁平交换机机身
        c.create_polygon(
            cx - 64, cy - 14, cx + 64, cy - 14,
            cx + 70, cy - 6, cx - 70, cy - 6,
            fill="#E0E7FF", outline=line, width=1.5,
        )
        c.create_rectangle(cx - 70, cy - 6, cx + 70, cy + 20, fill=body, outline=line, width=2)
        # 6 个 RJ45 网口 + 指示灯
        self._switch_leds = []
        for i in range(6):
            px = cx - 52 + i * 20
            c.create_rectangle(px, cy + 3, px + 13, cy + 14, fill="#FFFFFF", outline=line, width=1.3)
            c.create_rectangle(px + 3, cy + 1, px + 10, cy + 4, fill=line, outline=line)
            led = c.create_oval(px + 4, cy - 3, px + 9, cy + 1, fill="#22C55E", outline="")
            self._switch_leds.append(led)
        c.create_text(cx, cy + 33, text="交换机 / 路由器", font=("Microsoft YaHei UI", 9, "bold"), fill="#1E1B4B")
        c.create_text(cx, cy + 46, text="同网段自动发现", font=("Microsoft YaHei UI", 7), fill="#64748B")

    def _draw_dmm6500(self, cx, cy, state):
        """Keithley DMM6500 经典宽触控屏外形。"""
        c = self.canvas
        body, line, _ = self._theme(state)
        # 支脚
        c.create_rectangle(cx - 62, cy + 24, cx - 48, cy + 29, fill=line, outline=line)
        c.create_rectangle(cx + 48, cy + 24, cx + 62, cy + 29, fill=line, outline=line)
        # 机箱
        c.create_rectangle(cx - 72, cy - 26, cx + 72, cy + 24, fill=body, outline=line, width=2)
        # 顶部 Keithley 经典蓝灰细条
        c.create_rectangle(cx - 70, cy - 24, cx + 70, cy - 19, fill="#0F766E", outline="")
        # 宽触控显示屏
        c.create_rectangle(cx - 64, cy - 14, cx + 14, cy + 17, fill="#0F172A", outline=line, width=1.2)
        c.create_text(cx - 25, cy + 1, text="3.423 V", font=("Consolas", 11, "bold"), fill="#5EEAD4")
        # 右侧 4 个香蕉插孔 (HI/LO, SENSE)
        for dx, dy, jc in [(28, -5, "#DC2626"), (28, 10, "#1E293B"), (48, -5, "#DC2626"), (48, 10, "#1E293B")]:
            c.create_oval(cx + dx - 5, cy + dy - 5, cx + dx + 5, cy + dy + 5, fill="#FFFFFF", outline=jc, width=2)
            c.create_oval(cx + dx - 2, cy + dy - 2, cx + dx + 2, cy + dy + 2, fill=jc, outline="")
        # 右上角旋钮/按钮
        c.create_rectangle(cx + 58, cy - 10, cx + 66, cy - 2, outline=line, width=1)
        c.create_oval(cx + 58, cy + 4, cx + 66, cy + 12, outline=line, width=1.2)
        self._status_badge(cx + 64, cy - 21, state)
        c.create_text(cx, cy + 40, text="Keithley DMM6500 (电压表)", font=("Microsoft YaHei UI", 8, "bold"), fill="#0F172A")

    def _draw_keysight_34461a(self, cx, cy, state):
        """Keysight 34461A 经典双色面板与 3A 电流孔外形。"""
        c = self.canvas
        body, line, _ = self._theme(state)
        c.create_rectangle(cx - 62, cy + 24, cx - 48, cy + 29, fill=line, outline=line)
        c.create_rectangle(cx + 48, cy + 24, cx + 62, cy + 29, fill=line, outline=line)
        c.create_rectangle(cx - 72, cy - 26, cx + 72, cy + 24, fill=body, outline=line, width=2)
        # Keysight 标志性品红/暗红顶条
        c.create_rectangle(cx - 70, cy - 24, cx + 70, cy - 19, fill="#E11D48", outline="")
        # 显示屏
        c.create_rectangle(cx - 64, cy - 14, cx + 12, cy + 10, fill="#1E293B", outline=line, width=1.2)
        c.create_text(cx - 26, cy - 2, text="0.416 A", font=("Consolas", 11, "bold"), fill="#FDE047")
        # 软键条
        for i in range(5):
            bx = cx - 62 + i * 15
            c.create_rectangle(bx, cy + 13, bx + 11, cy + 18, fill="#CBD5E1", outline=line, width=0.8)
        # 3A / 10A 电流孔（右侧竖排突出）
        for dx, dy, jc in [(28, -5, "#DC2626"), (28, 10, "#1E293B"), (52, -5, "#DC2626"), (52, 10, "#1E293B")]:
            c.create_oval(cx + dx - 5, cy + dy - 5, cx + dx + 5, cy + dy + 5, fill="#FFFFFF", outline=jc, width=2)
            c.create_oval(cx + dx - 2, cy + dy - 2, cx + dx + 2, cy + dy + 2, fill=jc, outline="")
        c.create_text(cx + 40, cy - 14, text="3A", font=("Consolas", 7, "bold"), fill="#B91C1C")
        self._status_badge(cx + 64, cy - 21, state)
        c.create_text(cx, cy + 40, text="Keysight 34461A (电流表)", font=("Microsoft YaHei UI", 8, "bold"), fill="#0F172A")

    def _draw_it8811(self, cx, cy, state):
        """ITECH IT8811 经典电子负载外形（LED 屏 + 旋钮 + 按键 + 红黑端子）。"""
        c = self.canvas
        body, line, _ = self._theme(state)
        c.create_rectangle(cx - 60, cy + 25, cx - 46, cy + 30, fill=line, outline=line)
        c.create_rectangle(cx + 46, cy + 25, cx + 60, cy + 30, fill=line, outline=line)
        c.create_rectangle(cx - 70, cy - 27, cx + 70, cy + 25, fill=body, outline=line, width=2)
        # 左侧散热栅格
        for i in range(4):
            y = cy - 15 + i * 9
            c.create_line(cx - 63, y, cx - 50, y, fill="#64748B", width=1.5)
        # VFD 荧光屏
        c.create_rectangle(cx - 42, cy - 19, cx + 16, cy - 1, fill="#0F172A", outline=line, width=1.2)
        c.create_text(cx - 13, cy - 10, text="CR  100Ω", font=("Consolas", 9, "bold"), fill="#4ADE80")
        # 矩阵小按键
        for r in range(2):
            for col in range(4):
                bx = cx - 40 + col * 10
                by = cy + 5 + r * 8
                c.create_rectangle(bx, by, bx + 7, by + 5, fill="#E2E8F0", outline=line, width=0.8)
        # 飞梭旋钮
        c.create_oval(cx + 24, cy - 17, cx + 44, cy + 3, fill="#E2E8F0", outline=line, width=1.8)
        c.create_oval(cx + 31, cy - 10, cx + 37, cy - 4, fill=line, outline="")
        # 大号红黑负载接线柱
        c.create_oval(cx + 12, cy + 8, cx + 24, cy + 20, fill="#DC2626", outline="#7F1D1D", width=1.5)
        c.create_oval(cx + 30, cy + 8, cx + 42, cy + 20, fill="#1E293B", outline="#0F172A", width=1.5)
        # ON/OFF 小按钮
        c.create_rectangle(cx + 50, cy - 12, cx + 63, cy - 2, fill="#FEE2E2", outline="#DC2626", width=1)
        c.create_rectangle(cx + 50, cy + 6, cx + 63, cy + 16, fill="#FFFFFF", outline=line, width=1)
        self._status_badge(cx + 62, cy - 21, state)
        c.create_text(cx, cy + 41, text="ITECH IT8811 (电子负载)", font=("Microsoft YaHei UI", 8, "bold"), fill="#0F172A")

    def _draw_dut(self, cx, cy):
        c = self.canvas
        if self.dut_kind == "solar":
            # 太阳能板倾斜网格外形
            c.create_polygon(
                cx - 38, cy - 18, cx + 46, cy - 18,
                cx + 34, cy + 18, cx - 50, cy + 18,
                fill="#DBEAFE", outline="#1E40AF", width=2,
            )
            for t in (0.25, 0.5, 0.75):
                x_top = cx - 38 + 84 * t
                x_bot = cx - 50 + 84 * t
                c.create_line(x_top, cy - 18, x_bot, cy + 18, fill="#3B82F6", width=1)
            for t in (0.33, 0.66):
                xl = cx - 38 - 12 * t
                xr = cx + 46 - 12 * t
                yy = cy - 18 + 36 * t
                c.create_line(xl, yy, xr, yy, fill="#3B82F6", width=1)
            c.create_text(cx - 2, cy + 32, text="太阳能板", font=("Microsoft YaHei UI", 8, "bold"), fill="#1E3A8A")
        else:
            # 锂电池外形（正极极耳 + 电池本体）
            c.create_rectangle(cx - 18, cy - 24, cx - 8, cy - 16, fill="#E2E8F0", outline="#334155", width=1.5)
            c.create_rectangle(cx + 8, cy - 24, cx + 18, cy - 16, fill="#E2E8F0", outline="#334155", width=1.5)
            c.create_rectangle(cx - 30, cy - 16, cx + 30, cy + 20, fill="#F1F5F9", outline="#334155", width=2)
            c.create_text(cx - 13, cy - 7, text="+", font=("Consolas", 10, "bold"), fill="#DC2626")
            c.create_text(cx + 13, cy - 7, text="−", font=("Consolas", 10, "bold"), fill="#1E293B")
            c.create_text(cx, cy + 6, text="Li", font=("Microsoft YaHei UI", 10, "bold"), fill="#64748B")
            c.create_text(cx, cy + 32, text="锂电池", font=("Microsoft YaHei UI", 8, "bold"), fill="#334155")

    def _draw_topology(self):
        c = self.canvas
        c.delete("all")
        self._dots = []

        pc = (108, 72)
        sw = (356, 72)
        dmm = (618, 56)
        ks = (618, 162)
        load = (108, 224)
        dut = (356, 226)

        dmm_ok = self._device_status("dmm6500")
        ks_ok = self._device_status("keysight_34461a")
        load_ok = self._device_status("it8811")
        net_state = (
            None if self.network_report is None
            else (True if self.network_report.status == "ok"
                  else ("warn" if self.network_report.status == "warning" else False))
        )

        # ── 网线（实线蓝色，带动态数据点） ──
        lan_links = [
            ((pc[0] + 49, pc[1] - 8), (sw[0] - 72, sw[1]), net_state is not False),
            ((sw[0] + 72, sw[1] - 2), (dmm[0] - 74, dmm[1]), dmm_ok is not False),
            ((sw[0] + 72, sw[1] + 8), (ks[0] - 74, ks[1] - 8), ks_ok is not False),
        ]
        for (x1, y1), (x2, y2), active in lan_links:
            c.create_line(
                x1, y1, x2, y2,
                fill="#2563EB" if active else "#94A3B8",
                width=2.8, dash=() if active else (5, 4),
            )
            if active:
                dot = c.create_oval(x1 - 4, y1 - 4, x1 + 4, y1 + 4, fill="#60A5FA", outline="#FFFFFF")
                self._dots.append((dot, x1, y1, x2, y2))

        # ── USB 线（实线橙色，带动态数据点） ──
        usb_active = load_ok is not False
        ux1, uy1, ux2, uy2 = pc[0], pc[1] + 54, load[0], load[1] - 30
        c.create_line(
            ux1, uy1, ux2, uy2,
            fill="#EA580C" if usb_active else "#94A3B8",
            width=2.8, dash=() if usb_active else (5, 4),
        )
        c.create_text(ux1 - 24, (uy1 + uy2) / 2, text="USB", font=("Consolas", 8, "bold"), fill="#C2410C")
        if usb_active:
            dot = c.create_oval(ux1 - 4, uy1 - 4, ux1 + 4, uy1 + 4, fill="#FB923C", outline="#FFFFFF")
            self._dots.append((dot, ux1, uy1, ux2, uy2))

        # ── 测量回路（简洁虚线） ──
        c.create_line(load[0] + 72, load[1] + 6, dut[0] - 36, dut[1] + 6, fill="#475569", width=1.8, dash=(4, 3))
        c.create_line(dut[0] + 36, dut[1] + 6, ks[0] - 74, ks[1] + 12, fill="#475569", width=1.8, dash=(4, 3))
        c.create_line(dut[0] + 16, dut[1] - 20, dmm[0] - 74, dmm[1] + 14, fill="#0D9488", width=1.8, dash=(4, 3))

        # ── 绘制各硬件素描 ──
        self._draw_laptop(pc[0], pc[1], net_state)
        self._draw_switch(sw[0], sw[1])
        self._draw_dmm6500(dmm[0], dmm[1], dmm_ok)
        self._draw_keysight_34461a(ks[0], ks[1], ks_ok)
        self._draw_it8811(load[0], load[1], load_ok)
        self._draw_dut(dut[0], dut[1])

    def _animate(self):
        self._anim_phase = (self._anim_phase + 0.04) % 1.0
        for dot, x1, y1, x2, y2 in self._dots:
            t = self._anim_phase
            x = x1 + (x2 - x1) * t
            y = y1 + (y2 - y1) * t
            self.canvas.coords(dot, x - 4, y - 4, x + 4, y + 4)
        # 交换机端口灯轻微闪烁
        step = int(self._anim_phase * 12)
        for i, led in enumerate(self._switch_leds):
            on = ((step + i) % 3) != 0
            self.canvas.itemconfig(led, fill="#22C55E" if on else "#86EFAC")
        self._anim_after_id = self.after(65, self._animate)

    def _render_network_report(self, report: NetworkReport):
        self.report_text.configure(state=tk.NORMAL)
        self.report_text.delete("1.0", tk.END)

        if report is None:
            self.report_text.insert(tk.END, "正在检查本机网络...\n", "muted")
            self.report_text.configure(state=tk.DISABLED)
            return

        status_tag = {"ok": "ok", "warning": "warn", "error": "err"}.get(report.status, "muted")
        self.report_text.insert(tk.END, f"● {report.summary}\n", (status_tag, "bold"))

        for issue in report.issues:
            tag = {"error": "err", "warning": "warn"}.get(issue.level, "muted")
            self.report_text.insert(tk.END, f"  - {issue.title}\n", tag)
            if issue.suggestion:
                self.report_text.insert(tk.END, f"    {issue.suggestion}\n", "ok")

        kind_labels = {"lan": "LAN", "apipa": "APIPA", "vpn": "VPN", "virtual": "虚拟"}
        items = [
            f"[{kind_labels.get(a.kind, a.kind)}] {a.alias}: {a.ip}/{a.prefix_length}"
            for a in report.adapters if a.kind != "loopback"
        ]
        if items:
            self.report_text.insert(tk.END, "\n网卡: " + "  |  ".join(items[:4]) + "\n", "muted")
            for line in items[4:]:
                self.report_text.insert(tk.END, "      " + line + "\n", "muted")

        self.report_text.configure(state=tk.DISABLED)

    def refresh_network_check(self):
        self.check_btn.config(state=tk.DISABLED)
        self._render_network_report(None)

        def task():
            report = check_local_network()

            def _done():
                if not self.winfo_exists():
                    return
                self.network_report = report
                self._draw_topology()
                self._render_network_report(report)
                self.check_btn.config(state=tk.NORMAL)

            self.after(0, _done)

        threading.Thread(target=task, daemon=True).start()

    def _rescan_and_update(self):
        if self.on_rescan:
            self.on_rescan()
        self._on_close()

    def _on_close(self):
        if self._anim_after_id:
            try:
                self.after_cancel(self._anim_after_id)
            except tk.TclError:
                pass
            self._anim_after_id = None
        self.destroy()
