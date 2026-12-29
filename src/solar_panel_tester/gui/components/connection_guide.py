"""图形化连接与组网指南弹窗（含动态信号示意与本机网络配置自检结果）。"""
import tkinter as tk
from tkinter import ttk
import threading

from ...connection.diagnostics import NetworkReport, check_local_network


# 默认测量端接线说明（可在调用时按项目覆盖）
DEFAULT_WIRING_NOTE = (
    "• 最少需要设备：本机电脑 + 交换机/路由器 + IT8811 电子负载 + DMM6500 电压表 + Keysight 34461A 电流表（共 3 台仪器）。\n"
    "• 局域网连接：电脑、DMM6500、Keysight 34461A 均用网线接入同一台交换机（或同一路由器网段，如 192.168.1.x），不要求固定 88/89。\n"
    "• USB 连接：IT8811 电子负载通过 USB 数据线直连电脑。\n"
    "• 测量端接线（太阳能板 I-V 测试）：DMM6500 并联在太阳能板正负极两端；34461A 插电流孔串联在 IT8811 负载回路中。"
)


class ConnectionGuideDialog(tk.Toplevel):
    """带动态数据流示意图和本机网络自检的图形化连接帮助窗口。"""

    def __init__(
        self,
        parent,
        controller=None,
        network_report: NetworkReport = None,
        wiring_note: str = DEFAULT_WIRING_NOTE,
        on_rescan=None,
    ):
        super().__init__(parent)
        self.title("设备连接与局域网组网指南")
        self.geometry("760x580")
        self.minsize(720, 520)
        self.transient(parent)

        self.controller = controller
        self.network_report = network_report
        self.wiring_note = wiring_note
        self.on_rescan = on_rescan
        self._anim_after_id = None
        self._anim_phase = 0.0
        self._dots = []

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

        # 1. 顶部图形化动态拓扑示意
        topo_frame = ttk.LabelFrame(container, text="最小设备与交换机连接示意图（实时状态）", padding="6")
        topo_frame.pack(fill=tk.X, pady=(0, 8))

        self.canvas = tk.Canvas(
            topo_frame, width=710, height=235, background="#F8FAFC",
            highlightthickness=1, highlightbackground="#CBD5E1",
        )
        self.canvas.pack(fill=tk.X)

        # 2. 接线与组网要点
        note_frame = ttk.LabelFrame(container, text="最少设备与接线说明", padding="8")
        note_frame.pack(fill=tk.X, pady=(0, 8))
        note_label = tk.Label(
            note_frame, text=self.wiring_note, justify=tk.LEFT, anchor="w",
            wraplength=700, font=("Microsoft YaHei UI", 9),
        )
        note_label.pack(fill=tk.X)

        # 3. 本机网络配置自检报告
        net_frame = ttk.LabelFrame(container, text="本机网络配置自检（需与仪器处于同一局域网）", padding="6")
        net_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 8))

        self.report_text = tk.Text(
            net_frame, height=8, wrap=tk.WORD, state=tk.DISABLED,
            font=("Consolas", 9), background="#FFFFFF", relief=tk.FLAT,
        )
        scroll = ttk.Scrollbar(net_frame, orient=tk.VERTICAL, command=self.report_text.yview)
        self.report_text.configure(yscrollcommand=scroll.set)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.report_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.report_text.tag_config("ok", foreground="#15803D")
        self.report_text.tag_config("warn", foreground="#B45309")
        self.report_text.tag_config("err", foreground="#B91C1C")
        self.report_text.tag_config("muted", foreground="#475569")
        self.report_text.tag_config("bold", font=("Microsoft YaHei UI", 9, "bold"))

        # 4. 底部操作按钮
        btn_bar = ttk.Frame(container)
        btn_bar.pack(fill=tk.X)
        self.check_btn = ttk.Button(btn_bar, text="重新检查本机网络", command=self.refresh_network_check)
        self.check_btn.pack(side=tk.LEFT, padx=(0, 6))
        if self.on_rescan:
            ttk.Button(btn_bar, text="重新扫描设备", command=self._rescan_and_update).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(btn_bar, text="关闭", command=self._on_close).pack(side=tk.RIGHT)

    def _device_status(self, key):
        if not self.controller:
            return None
        return {
            "it8811": bool(getattr(self.controller, "it8811_connected", False)),
            "dmm6500": bool(getattr(self.controller, "dmm6500_connected", False)),
            "keysight_34461a": bool(getattr(self.controller, "keysight_34461a_connected", False)),
        }.get(key)

    def _draw_node(self, x, y, w, h, title, subtitle, fill, outline, status_text="", status_color="#475569"):
        x0, y0, x1, y1 = x - w / 2, y - h / 2, x + w / 2, y + h / 2
        self.canvas.create_rectangle(x0, y0, x1, y1, fill=fill, outline=outline, width=2)
        self.canvas.create_text(x, y - 14, text=title, font=("Microsoft YaHei UI", 9, "bold"), fill="#0F172A")
        self.canvas.create_text(x, y + 3, text=subtitle, font=("Microsoft YaHei UI", 8), fill="#334155")
        if status_text:
            self.canvas.create_text(x, y + 18, text=status_text, font=("Microsoft YaHei UI", 8, "bold"), fill=status_color)

    def _node_colors(self, connected):
        if connected is True:
            return "#DCFCE7", "#16A34A", "● 已连接", "#15803D"
        if connected is False:
            return "#FEE2E2", "#DC2626", "● 未连接", "#B91C1C"
        return "#E0F2FE", "#0284C7", "", "#0369A1"

    def _draw_topology(self):
        c = self.canvas
        c.delete("all")
        self._dots = []

        # 坐标布局（中心 710x235）
        pc = (120, 72)
        sw = (355, 72)
        dmm = (590, 44)
        ks = (590, 128)
        load = (120, 182)
        dut = (355, 182)

        dmm_ok = self._device_status("dmm6500")
        ks_ok = self._device_status("keysight_34461a")
        load_ok = self._device_status("it8811")
        net_ok = None if self.network_report is None else (self.network_report.status != "error")

        # 连线：网线 (实线蓝色)
        lan_links = [
            ((pc[0] + 72, pc[1]), (sw[0] - 78, sw[1]), "网线 (同网段)", "#2563EB", net_ok is not False),
            ((sw[0] + 78, sw[1] - 12), (dmm[0] - 82, dmm[1]), "网线 (LAN)", "#2563EB", dmm_ok is not False),
            ((sw[0] + 78, sw[1] + 12), (ks[0] - 82, ks[1]), "网线 (LAN)", "#2563EB", ks_ok is not False),
        ]
        for (x1, y1), (x2, y2), label, color, active in lan_links:
            line_color = color if active else "#94A3B8"
            c.create_line(x1, y1, x2, y2, fill=line_color, width=3, dash=() if active else (5, 4))
            mx, my = (x1 + x2) / 2, (y1 + y2) / 2 - 12
            c.create_text(mx, my, text=label, font=("Microsoft YaHei UI", 8), fill="#1E40AF" if active else "#64748B")
            if active:
                dot = c.create_oval(x1 - 4, y1 - 4, x1 + 4, y1 + 4, fill="#3B82F6", outline="#FFFFFF")
                self._dots.append((dot, x1, y1, x2, y2))

        # 连线：USB (实线橙色)
        usb_color = "#EA580C" if load_ok is not False else "#94A3B8"
        c.create_line(pc[0], pc[1] + 30, load[0], load[1] - 30, fill=usb_color, width=3, dash=() if load_ok is not False else (5, 4))
        c.create_text(pc[0] - 34, (pc[1] + load[1]) / 2, text="USB线", font=("Microsoft YaHei UI", 8), fill="#C2410C")
        if load_ok is not False:
            dot = c.create_oval(pc[0] - 4, pc[1] + 26, pc[0] + 4, pc[1] + 34, fill="#F97316", outline="#FFFFFF")
            self._dots.append((dot, pc[0], pc[1] + 30, load[0], load[1] - 30))

        # 测量回路示意（虚线灰色）
        c.create_line(load[0] + 72, load[1], dut[0] - 66, dut[1], fill="#475569", width=2, dash=(4, 3))
        c.create_text((load[0] + dut[0]) / 2, load[1] - 12, text="负载回路", font=("Microsoft YaHei UI", 7), fill="#475569")
        c.create_line(dut[0] + 66, dut[1], ks[0] - 82, ks[1] + 14, fill="#475569", width=2, dash=(4, 3))
        c.create_text(470, 168, text="串联电流", font=("Microsoft YaHei UI", 7), fill="#475569")
        c.create_line(dut[0] + 66, dut[1] - 14, dmm[0] - 82, dmm[1] + 22, fill="#0D9488", width=2, dash=(4, 3))
        c.create_text(490, 108, text="并联电压", font=("Microsoft YaHei UI", 7), fill="#0F766E")

        # 绘制各节点
        pc_fill, pc_out, pc_st, pc_sc = (
            ("#DCFCE7", "#16A34A", "● 网络正常", "#15803D") if self.network_report and self.network_report.status == "ok"
            else ("#FEF3C7", "#D97706", "● 有网络提示", "#B45309") if self.network_report and self.network_report.status == "warning"
            else ("#FEE2E2", "#DC2626", "● 网络异常", "#B91C1C") if self.network_report
            else ("#E0F2FE", "#0284C7", "● 检查中...", "#0369A1")
        )
        self._draw_node(pc[0], pc[1], 144, 58, "本机电脑 (PC)", "运行本测试软件", pc_fill, pc_out, pc_st, pc_sc)
        self._draw_node(sw[0], sw[1], 156, 56, "交换机 / 路由器", "同一局域网 (如 192.168.1.x)", "#EEF2FF", "#4F46E5", "自动扫描 5025/111 端口", "#4338CA")
        self._draw_node(dmm[0], dmm[1], 164, 56, "Keithley DMM6500", "电压表 (DCV)", *self._node_colors(dmm_ok))
        self._draw_node(ks[0], ks[1], 164, 56, "Keysight 34461A", "电流表 (DCI)", *self._node_colors(ks_ok))
        self._draw_node(load[0], load[1], 144, 58, "ITECH IT8811", "电子负载 (USB)", *self._node_colors(load_ok))
        self._draw_node(dut[0], dut[1], 132, 48, "被测件 (DUT)", "电池 / 太阳能板", "#F1F5F9", "#64748B")

    def _animate(self):
        self._anim_phase = (self._anim_phase + 0.04) % 1.0
        for dot, x1, y1, x2, y2 in self._dots:
            t = self._anim_phase
            x = x1 + (x2 - x1) * t
            y = y1 + (y2 - y1) * t
            self.canvas.coords(dot, x - 4, y - 4, x + 4, y + 4)
        self._anim_after_id = self.after(60, self._animate)

    def _render_network_report(self, report: NetworkReport):
        self.report_text.configure(state=tk.NORMAL)
        self.report_text.delete("1.0", tk.END)

        if report is None:
            self.report_text.insert(tk.END, "正在检查本机网络配置，请稍候...\n", "muted")
            self.report_text.configure(state=tk.DISABLED)
            return

        status_tag = {"ok": "ok", "warning": "warn", "error": "err"}.get(report.status, "muted")
        self.report_text.insert(tk.END, f"总体状态：{report.summary}\n\n", (status_tag, "bold"))

        if report.issues:
            self.report_text.insert(tk.END, "发现的注意事项：\n", "bold")
            for idx, issue in enumerate(report.issues, 1):
                tag = {"error": "err", "warning": "warn"}.get(issue.level, "muted")
                self.report_text.insert(tk.END, f"  {idx}. {issue.title}\n", tag)
                self.report_text.insert(tk.END, f"     {issue.detail}\n", "muted")
                if issue.suggestion:
                    self.report_text.insert(tk.END, f"     建议：{issue.suggestion}\n", "ok")
            self.report_text.insert(tk.END, "\n")

        self.report_text.insert(tk.END, "本机 IPv4 网卡列表：\n", "bold")
        kind_labels = {
            "lan": "局域网",
            "apipa": "未分配(APIPA)",
            "vpn": "VPN/组网",
            "virtual": "虚拟网卡",
            "loopback": "回环",
        }
        for a in report.adapters:
            if a.kind == "loopback":
                continue
            tag = "ok" if a.kind == "lan" else ("warn" if a.kind in ("apipa", "vpn") else "muted")
            k_label = kind_labels.get(a.kind, a.kind)
            self.report_text.insert(
                tk.END,
                f"  - [{k_label}] {a.alias}: {a.ip}/{a.prefix_length}\n",
                tag,
            )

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
