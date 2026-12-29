import logging
import os
import subprocess
import threading
import time
import tkinter as tk
from datetime import datetime
from tkinter import messagebox

import customtkinter as ctk

from ..config import Config
from ..connection.diagnostics import check_local_network
from ..data.feishu import FeishuSheetsClient, load_feishu_config, parse_sheet_url
from ..data.manager import is_ocv_stabilized, should_record_auto_point
from .components.about_dialog import AboutDialog
from .components.connection_guide import ConnectionGuideDialog
from .components.connection_panel import ConnectionPanel
from .components.control_panel import ControlPanel
from .components.data_panel import DataPanel
from .components.feishu_dialog import FeishuDialog
from .components.kpi_bar import KPIBar
from .theme import (
    CTK_COLORS,
    CTK_FONT_BOLD,
    CTK_FONT_SMALL,
    CTK_FONT_TITLE,
    apply_theme,
    load_theme_mode,
    save_theme_mode,
)


class MainWindow:
    def __init__(self, root, device_controller, data_manager):
        self.root = root
        self.device_controller = device_controller
        self.data_manager = data_manager
        self.connection_manager = device_controller.connection_manager

        self.theme_mode = load_theme_mode()
        self.root.title(Config.WINDOW_TITLE)
        self.root.geometry("1040x700")
        self.root.minsize(920, 620)
        apply_theme(self.root, self.theme_mode)

        self.is_collecting = False
        self._stop_collecting = False
        self.manual_mode = False
        self.auto_collect_start_time: str | None = None
        self._last_network_report = None
        self._guide_dialog = None

        self.create_widgets()
        self.setup_menu()

        threading.Thread(target=self.scan_devices, daemon=True).start()

    def create_widgets(self):
        main_frame = ctk.CTkFrame(self.root, fg_color=CTK_COLORS["bg"], corner_radius=0)
        main_frame.pack(fill="both", expand=True)

        content = ctk.CTkFrame(main_frame, fg_color="transparent")
        content.pack(fill="both", expand=True, padx=14, pady=12)

        # 1. 设备连接面板（右上角带深/浅主题切换）
        self.connection_panel = ConnectionPanel(
            content,
            self.device_controller,
            on_connect_status_change=self.on_device_status_change,
            on_rescan=self.on_rescan_clicked,
            on_network_check=self.run_network_check,
            on_open_guide=self.open_connection_guide,
            on_toggle_theme=self.toggle_theme,
            theme_mode=self.theme_mode,
        )
        self.connection_panel.pack(fill="x", pady=(0, 10))

        # 2. 4 格实时 KPI 读数条
        self.kpi_bar = KPIBar(content)
        self.kpi_bar.pack(fill="x", pady=(0, 10))

        # 3. 数据采集圆角卡片（左：独留全自动采集；右：手动模式 + OCV + IT8811）
        trigger_card = ctk.CTkFrame(
            content,
            fg_color=CTK_COLORS["surface"],
            border_color=CTK_COLORS["border"],
            border_width=1,
            corner_radius=12,
        )
        trigger_card.pack(fill="x", pady=(0, 10))

        trigger_inner = ctk.CTkFrame(trigger_card, fg_color="transparent")
        trigger_inner.pack(fill="x", padx=14, pady=12)

        trigger_inner.grid_columnconfigure(0, weight=1)
        trigger_inner.grid_columnconfigure(1, weight=0)
        trigger_inner.grid_columnconfigure(2, weight=0)
        trigger_inner.grid_rowconfigure(0, weight=1)

        # 左侧：独留「▶ 全自动采集」主按钮
        left_auto_frame = ctk.CTkFrame(trigger_inner, fg_color="transparent")
        left_auto_frame.grid(row=0, column=0, sticky="nsew", padx=(4, 18))

        auto_center = ctk.CTkFrame(left_auto_frame, fg_color="transparent")
        auto_center.pack(expand=True)

        self.auto_collect_button = ctk.CTkButton(
            auto_center,
            text="▶ 全自动采集",
            command=self.on_auto_collect_clicked,
            width=188,
            height=48,
            corner_radius=10,
            font=CTK_FONT_TITLE,
            fg_color=CTK_COLORS["primary"],
            hover_color=CTK_COLORS["primary_hover"],
            text_color="#FFFFFF",
            state="disabled",
        )
        self.auto_collect_button.pack()

        ctk.CTkLabel(
            auto_center,
            text="OCV 判稳 → 7500 → 100 Ω（ΔV ≥ 0.10 V）",
            font=CTK_FONT_SMALL,
            text_color=CTK_COLORS["muted"],
        ).pack(pady=(8, 0))

        # 细竖分割线
        divider = ctk.CTkFrame(
            trigger_inner,
            width=1,
            fg_color=CTK_COLORS["border"],
            corner_radius=0,
        )
        divider.grid(row=0, column=1, sticky="ns", pady=2)

        # 右侧：手动模式开关 + OCV + IT8811 手动控制子卡片
        right_manual_frame = ctk.CTkFrame(trigger_inner, fg_color="transparent")
        right_manual_frame.grid(row=0, column=2, sticky="ns", padx=(18, 0))

        manual_top_row = ctk.CTkFrame(right_manual_frame, fg_color="transparent")
        manual_top_row.pack(fill="x", pady=(0, 8))

        self.manual_mode_button = ctk.CTkButton(
            manual_top_row,
            text="手动模式",
            width=96,
            height=28,
            corner_radius=8,
            font=CTK_FONT_SMALL,
            fg_color=CTK_COLORS["btn_sec"],
            hover_color=CTK_COLORS["btn_sec_hover"],
            text_color=CTK_COLORS["text"],
            border_color=CTK_COLORS["btn_sec_border"],
            border_width=1,
            state="disabled",
            command=self.toggle_manual_mode,
        )
        self.manual_mode_button.pack(side="left")

        self.ocv_button = ctk.CTkButton(
            manual_top_row,
            text="测开路电压 (OCV)",
            width=128,
            height=28,
            corner_radius=8,
            font=CTK_FONT_SMALL,
            fg_color=CTK_COLORS["btn_sec"],
            hover_color=CTK_COLORS["btn_sec_hover"],
            text_color=CTK_COLORS["text"],
            border_color=CTK_COLORS["btn_sec_border"],
            border_width=1,
            state="disabled",
            command=self.measure_ocv,
        )
        self.ocv_button.pack(side="right")

        self.control_panel = ControlPanel(right_manual_frame, self.device_controller)
        self.control_panel.set_output_state_callback(self.on_output_state_changed)
        self.control_panel.pack(fill="x")

        # 同宽 116px 右对齐，与上方「设置电阻」严格上下对齐
        self.trigger_button = ctk.CTkButton(
            self.control_panel.switch_frame,
            text="手动触发采集",
            width=ControlPanel.ACTION_BTN_WIDTH,
            height=30,
            corner_radius=8,
            font=CTK_FONT_SMALL,
            fg_color=CTK_COLORS["btn_sec"],
            hover_color=CTK_COLORS["btn_sec_hover"],
            text_color=CTK_COLORS["text"],
            border_color=CTK_COLORS["btn_sec_border"],
            border_width=1,
            state="disabled",
            command=self.manual_trigger,
        )
        self.trigger_button.pack(side="right")

        # 4. 数据记录面板
        self.data_panel = DataPanel(
            content,
            self.data_manager,
            on_upload_feishu=self.upload_to_feishu,
            on_open_feishu_settings=self.open_feishu_dialog,
        )
        self.data_panel.pack(fill="both", expand=True)

    def toggle_theme(self):
        """一键在 A（深色仪器风）与 B（极简现代浅色）间切换并持久化。"""
        self.theme_mode = "light" if self.theme_mode == "dark" else "dark"
        ctk.set_appearance_mode(self.theme_mode)
        self.data_panel.apply_theme_mode(self.theme_mode)
        self.connection_panel.set_theme_button_mode(self.theme_mode)
        save_theme_mode(self.theme_mode)
        logging.info("已切换界面主题: %s", self.theme_mode)

    def setup_menu(self):
        menubar = tk.Menu(self.root)
        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="保存数据到CSV", command=self.save_to_csv)
        file_menu.add_command(label="上传数据到飞书", command=self.upload_to_feishu)
        file_menu.add_separator()
        file_menu.add_command(label="退出", command=self.on_closing)
        menubar.add_cascade(label="文件", menu=file_menu)

        settings_menu = tk.Menu(menubar, tearoff=0)
        settings_menu.add_command(label="飞书云文档设置...", command=self.open_feishu_dialog)
        settings_menu.add_separator()
        settings_menu.add_command(label="切换深色 / 浅色主题", command=self.toggle_theme)
        menubar.add_cascade(label="设置", menu=settings_menu)

        self.root.config(menu=menubar)
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)

        help_menu = tk.Menu(menubar, tearoff=0)
        help_menu.add_command(label="连接与组网指南...", command=self.open_connection_guide)
        help_menu.add_separator()
        help_menu.add_command(label="关于本软件...", command=self.open_about)
        menubar.add_cascade(label="帮助", menu=help_menu)

    def open_feishu_dialog(self):
        dlg = getattr(self, "_feishu_dialog", None)
        if dlg is not None and dlg.winfo_exists():
            dlg.lift()
            dlg.focus_force()
            return
        self._feishu_dialog = FeishuDialog(
            self.root,
            self.data_manager,
            get_test_timestamp=lambda: self.auto_collect_start_time,
        )

    def upload_to_feishu(self):
        if not self.data_manager.data or self.data_manager.column_count == 0:
            messagebox.showinfo("提示", "当前没有测试数据可上传")
            return

        cfg = load_feishu_config()
        if not cfg.app_id or not cfg.app_secret:
            messagebox.showinfo("请先配置飞书", "尚未配置 App ID / App Secret，请先在设置中填写。")
            self.open_feishu_dialog()
            return

        try:
            token, url_sheet_id = parse_sheet_url(cfg.spreadsheet_url)
            sheet_id = cfg.sheet_id or url_sheet_id
            if not sheet_id:
                raise ValueError("尚未选择目标子表")
        except Exception as exc:
            messagebox.showerror("飞书配置错误", str(exc))
            self.open_feishu_dialog()
            return

        resistances = list(self.data_manager.data[0])
        voltages = list(self.data_manager.data[1])
        currents = list(self.data_manager.data[2]) if len(self.data_manager.data) > 2 else []

        self.data_panel.feishu_upload_button.configure(state="disabled")
        test_timestamp = self.auto_collect_start_time

        def task():
            try:
                client = FeishuSheetsClient(cfg.app_id, cfg.app_secret)
                result = client.append_sample_block(
                    token,
                    sheet_id,
                    resistances,
                    voltages,
                    currents,
                    timestamp=test_timestamp,
                    start_col=cfg.start_col,
                    gap_rows=5,
                )

                def _ok():
                    self.data_panel.feishu_upload_button.configure(state="normal")
                    ocv_note = "含 OCV + " if result["has_ocv"] else ""
                    msg = (
                        f"已成功追加 {result['sample_name']} 到飞书\n"
                        f"子表：{sheet_id}｜行：R{result['start_row']}–R{result['end_row']}\n"
                        f"数据：{ocv_note}{result['load_count']} 个带载点｜时间：{result['timestamp']}"
                    )
                    logging.info(msg.replace("\n", " "))
                    messagebox.showinfo("上传成功", msg)

                self.root.after(0, _ok)
            except Exception as exc:
                logging.error("上传飞书失败: %s", exc)

                def _err(err=str(exc)):
                    self.data_panel.feishu_upload_button.configure(state="normal")
                    messagebox.showerror("上传飞书失败", err)

                self.root.after(0, _err)

        threading.Thread(target=task, daemon=True).start()

    def open_about(self):
        dlg = getattr(self, "_about_dialog", None)
        if dlg is not None and dlg.winfo_exists():
            dlg.lift()
            dlg.focus_force()
            return
        self._about_dialog = AboutDialog(self.root)

    def scan_devices(self):
        self._run_scan_and_connect(disconnect_first=False)

    def on_rescan_clicked(self):
        threading.Thread(target=self.rescan_devices, daemon=True).start()

    def rescan_devices(self):
        self._run_scan_and_connect(disconnect_first=True)

    def _run_scan_and_connect(self, disconnect_first=False):
        if not disconnect_first:
            self.root.after(0, lambda: self.connection_panel.set_status_text("正在扫描设备...", "warn"))

        current_list = []
        current_info = {}

        def _update_list(display_text, resource, device_key):
            if display_text not in current_list:
                current_list.append(display_text)
                current_info[display_text] = resource
                self.connection_panel.update_device_list(
                    current_list, current_info, None, None, None
                )

        def on_device_found(display_text, resource, device_key):
            self.root.after(0, lambda: _update_list(display_text, resource, device_key))

        if disconnect_first:
            if self.device_controller.dmm6500_connected:
                self.device_controller.disconnect_dmm6500()
            if self.device_controller.keysight_34461a_connected:
                self.device_controller.disconnect_keysight_34461a()
            if self.device_controller.it8811_connected:
                self.device_controller.disconnect_it8811()

        action_label = "重新扫描" if disconnect_first else "扫描"
        try:
            net_report = check_local_network()
            self._last_network_report = net_report
            if net_report.status != "ok":
                logging.warning("本机网络自检提示: %s", net_report.summary)
                self.root.after(
                    0,
                    lambda r=net_report: (
                        self.connection_panel.set_status_text(f"{r.summary}，正在扫描设备...", "warn"),
                        self.connection_panel.set_guide_alert(True, r.summary),
                    ),
                )

            scan_result = self.device_controller.scan_devices(
                on_device_found=on_device_found
            )
            device_list, device_info, it8811, dmm, keysight = scan_result

            def phase2_connect():
                self.connection_panel.update_device_list(
                    device_list, device_info, it8811, dmm, keysight
                )

                if not any([it8811, dmm, keysight]):
                    hint = "未找到设备"
                    if self._last_network_report and self._last_network_report.status != "ok":
                        hint = f"未找到设备（{self._last_network_report.summary}）"
                    self.connection_panel.on_scan_complete(False, hint, show_guide_hint=True)
                    logging.warning("%s完成，未找到任何已知设备", action_label)
                    return

                self.connection_panel.set_status_text("正在连接设备...", "warn")

                def on_connect(device_key, success, msg):
                    self.root.after(0, lambda: self._update_device_status(device_key, success, msg))

                def do_auto_connect():
                    self.connection_manager.auto_connect(
                        scan_result, self.device_controller, on_connect=on_connect
                    )

                    connected_count = sum([
                        self.device_controller.it8811_connected,
                        self.device_controller.dmm6500_connected,
                        self.device_controller.keysight_34461a_connected,
                    ])
                    total = sum([1 for d in [it8811, dmm, keysight] if d])
                    all_three = connected_count == 3

                    msg = f"{action_label}完成 ({connected_count}/{total} 已连接)"
                    self.root.after(
                        0,
                        lambda: self.connection_panel.on_scan_complete(
                            connected_count > 0,
                            msg,
                            show_guide_hint=not all_three,
                        ),
                    )
                    logging.info(msg)

                threading.Thread(target=do_auto_connect, daemon=True).start()

            self.root.after(0, phase2_connect)

        except Exception as exc:
            logging.error("%s设备出错: %s", action_label, exc)
            self.root.after(
                0,
                lambda e=str(exc): self.connection_panel.on_scan_complete(
                    False, f"{action_label}失败: {e}", show_guide_hint=True
                ),
            )

    def run_network_check(self):
        self.connection_panel.set_status_text("正在检测本机网络...", "warn")

        def task():
            report = check_local_network()
            self._last_network_report = report

            def show():
                ok = report.status == "ok"
                self.connection_panel.set_status_text(report.summary, "ok" if ok else "warn")
                self.connection_panel.set_guide_alert(not ok, report.summary)
                detail_lines = [report.summary]
                if report.ipv4_interfaces:
                    detail_lines.append("")
                    detail_lines.append("已识别 IPv4 网卡：")
                    for nic in report.ipv4_interfaces:
                        detail_lines.append(f"  - {nic}")
                if not ok:
                    detail_lines.append("")
                    detail_lines.append("建议：点击右上角「连接指南」查看接线与静态 IP 步骤。")
                    messagebox.showwarning("网络自检", "\n".join(detail_lines))
                else:
                    messagebox.showinfo("网络自检", "\n".join(detail_lines))

            self.root.after(0, show)

        threading.Thread(target=task, daemon=True).start()

    def open_connection_guide(self):
        if self._guide_dialog is not None and self._guide_dialog.winfo_exists():
            self._guide_dialog.lift()
            self._guide_dialog.focus_force()
            self._guide_dialog.refresh_status()
            return
        self._guide_dialog = ConnectionGuideDialog(
            self.root,
            self.device_controller,
            network_report_provider=lambda: self._last_network_report,
            on_rescan=self.on_rescan_clicked,
        )

    def on_output_state_changed(self, is_on):
        self._sync_trigger_button()

    def toggle_manual_mode(self):
        if self.is_collecting:
            return
        if not self.device_controller.it8811_connected:
            messagebox.showwarning("提示", "请先连接 IT8811 电子负载")
            return
        self.manual_mode = not self.manual_mode
        logging.info("已%s手动模式", "启用" if self.manual_mode else "退出")
        self._sync_trigger_button()

    def _set_collecting_button_state(self, running: bool):
        if running:
            self.auto_collect_button.configure(
                text="■ 停止采集",
                fg_color=CTK_COLORS["warn_bg"],
                hover_color=CTK_COLORS["warn_bg"],
                text_color=CTK_COLORS["warn"],
                border_color=CTK_COLORS["warn"],
                border_width=1,
                state="normal",
            )
        else:
            self.auto_collect_button.configure(
                text="▶ 全自动采集",
                fg_color=CTK_COLORS["primary"],
                hover_color=CTK_COLORS["primary_hover"],
                text_color="#FFFFFF",
                border_width=0,
            )

    def on_auto_collect_clicked(self):
        if self.is_collecting:
            self.stop_auto_collect()
        else:
            self.auto_collect()

    def _sync_trigger_button(self):
        it8811_ok = self.device_controller.it8811_connected
        dmm_ok = self.device_controller.dmm6500_connected
        all_connected = it8811_ok and dmm_ok and self.device_controller.keysight_34461a_connected
        output_on = self.control_panel.output_state == "ON"

        if not it8811_ok and self.manual_mode:
            self.manual_mode = False

        if it8811_ok and self.manual_mode and not self.is_collecting:
            self.control_panel.set_title("IT8811 手动控制（已启用）", active=True)
            self.control_panel.enable_controls()
        else:
            self.control_panel.set_title("IT8811 手动控制（点击「手动模式」启用）", active=False)
            self.control_panel.disable_controls()

        if self.manual_mode:
            self.manual_mode_button.configure(
                text="手动模式 ✓",
                fg_color=CTK_COLORS["primary_soft"],
                text_color=CTK_COLORS["primary"],
                border_color=CTK_COLORS["primary"],
                state="normal" if (it8811_ok and not self.is_collecting) else "disabled",
            )
        else:
            self.manual_mode_button.configure(
                text="手动模式",
                fg_color=CTK_COLORS["btn_sec"],
                text_color=CTK_COLORS["text"],
                border_color=CTK_COLORS["btn_sec_border"],
                state="normal" if (it8811_ok and not self.is_collecting) else "disabled",
            )

        self.trigger_button.configure(
            state="normal" if (all_connected and self.manual_mode and output_on and not self.is_collecting) else "disabled"
        )
        if not self.is_collecting:
            self.auto_collect_button.configure(state="normal" if all_connected else "disabled")
        self.ocv_button.configure(state="normal" if (dmm_ok and not self.is_collecting) else "disabled")

    def measure_ocv(self):
        if self.is_collecting:
            return
        if not self.device_controller.dmm6500_connected:
            messagebox.showerror("错误", "请先连接 DMM6500 万用表")
            return

        self.is_collecting = True
        self.ocv_button.configure(state="disabled")
        self.trigger_button.configure(state="disabled")
        self.manual_mode_button.configure(state="disabled")
        self.auto_collect_button.configure(state="disabled")

        def task():
            try:
                if self.device_controller.it8811_connected:
                    off_ok, off_msg = self.device_controller.toggle_output("OFF")
                    if not off_ok:
                        self.root.after(
                            0,
                            lambda m=off_msg: messagebox.showerror(
                                "错误", f"断开 IT8811 负载失败: {m}"
                            ),
                        )
                        return
                    self.root.after(0, lambda: self.control_panel.sync_output_ui(False))
                    time.sleep(0.3)

                volt_ok, voltage = self.device_controller.get_voltage()
                if not volt_ok:
                    self.root.after(
                        0,
                        lambda v=voltage: messagebox.showerror(
                            "错误", f"获取开路电压失败: {v}"
                        ),
                    )
                    return

                try:
                    voltage_str = f"{float(voltage):.4f}"
                except (ValueError, TypeError):
                    voltage_str = str(voltage)

                success, count = self.data_manager.record_data("∞", voltage_str, "")
                if success:
                    self.root.after(
                        0,
                        lambda c=count, v=voltage_str: (
                            self.data_panel.add_data_column(c, "∞", v, ""),
                            self.kpi_bar.update_ocv(v),
                        ),
                    )
                    logging.info("测得开路电压 (OCV): %s V（已标记电阻为 ∞）", voltage_str)
                else:
                    logging.error("记录开路电压失败: %s", count)

            except Exception as exc:
                logging.error("测开路电压异常: %s", exc)
                self.root.after(
                    0, lambda e=str(exc): messagebox.showerror("错误", f"测开路电压异常: {e}")
                )
            finally:
                self.is_collecting = False
                self.root.after(0, self._sync_trigger_button)

        threading.Thread(target=task, daemon=True).start()

    def on_device_status_change(self, device_type, connected):
        if device_type == "it8811" and not connected:
            self.manual_mode = False
        self._sync_trigger_button()

    def _update_device_status(self, device_key, success, msg):
        self.connection_panel.set_device_status(device_key, success, msg)
        self.on_device_status_change(device_key, success)

    def manual_trigger(self):
        if self.is_collecting:
            return
        self.is_collecting = True
        self.trigger_button.configure(state="disabled")
        self.manual_mode_button.configure(state="disabled")
        self.auto_collect_button.configure(state="disabled")
        self.ocv_button.configure(state="disabled")

        def task():
            try:
                try:
                    default_res = self.control_panel.value_entry.get()
                except AttributeError:
                    default_res = "7500"

                measurements = self.device_controller.get_all_measurements(
                    default_resistance=default_res
                )
                res_success, resistance = measurements["resistance"]
                volt_success, voltage = measurements["voltage"]
                curr_success, current = measurements["current"]

                if not res_success and not resistance:
                    resistance = default_res

                if not volt_success:
                    self.root.after(
                        0, lambda: messagebox.showerror("错误", f"获取电压失败: {voltage}")
                    )
                    return

                if curr_success:
                    try:
                        current = f"{float(current) * 1e6:.6f}"
                    except (ValueError, TypeError):
                        pass
                else:
                    current = ""

                try:
                    voltage = f"{float(voltage):.4f}"
                except (ValueError, TypeError):
                    pass

                success, count = self.data_manager.record_data(resistance, voltage, current)
                if success:
                    self.root.after(
                        0,
                        lambda c=count, r=resistance, v=voltage, i=current: (
                            self.data_panel.add_data_column(c, r, v, i),
                            self.kpi_bar.update_measurement(v, i),
                        ),
                    )
                    logging.info("采集成功: R=%s, V=%s, I=%s", resistance, voltage, current)
                else:
                    logging.error("记录失败: %s", count)

            except Exception as exc:
                logging.error("触发失败: %s", exc)
            finally:
                self.is_collecting = False
                self.root.after(0, self._sync_trigger_button)

        threading.Thread(target=task, daemon=True).start()

    def stop_auto_collect(self):
        self._stop_collecting = True
        logging.info("用户请求停止自动采集")

    def auto_collect(self):
        if self.is_collecting:
            return
        self.is_collecting = True
        self._stop_collecting = False
        self.auto_collect_start_time = None

        if not (
            self.device_controller.it8811_connected
            and self.device_controller.dmm6500_connected
            and self.device_controller.keysight_34461a_connected
        ):
            messagebox.showerror("错误", "请先连接所有设备")
            self.is_collecting = False
            return

        self.manual_mode = False
        self.trigger_button.configure(state="disabled")
        self.manual_mode_button.configure(state="disabled")
        self.ocv_button.configure(state="disabled")
        self.control_panel.disable_controls()
        self._set_collecting_button_state(True)

        def task():
            try:
                off_ok, off_msg = self.device_controller.toggle_output("OFF")
                if not off_ok:
                    self.root.after(
                        0,
                        lambda m=off_msg: messagebox.showerror(
                            "错误", f"断开负载测开路电压失败: {m}"
                        ),
                    )
                    return
                self.root.after(0, lambda: self.control_panel.sync_output_ui(False))

                ocv_samples: list[float] = []
                max_ocv = Config.OCV_STABLE_MAX_SAMPLES
                consec = Config.OCV_STABLE_CONSECUTIVE
                tol_v = Config.OCV_STABLE_TOLERANCE_V
                interval_s = Config.OCV_SAMPLE_INTERVAL_S

                ocv_stabilized = False
                for _ in range(max_ocv):
                    if self._stop_collecting:
                        self.root.after(0, lambda: logging.info("全自动采集在开路电压阶段被停止"))
                        return
                    time.sleep(interval_s)
                    volt_ok, volt_raw = self.device_controller.get_voltage()
                    if not volt_ok:
                        logging.warning("开路电压采样失败: %s", volt_raw)
                        continue
                    try:
                        ocv_samples.append(float(volt_raw))
                    except (ValueError, TypeError):
                        continue
                    if is_ocv_stabilized(ocv_samples, consecutive=consec, tolerance_v=tol_v):
                        ocv_stabilized = True
                        logging.info("开路电压已稳定（共采样 %d 次）", len(ocv_samples))
                        break

                if not ocv_samples:
                    self.root.after(
                        0, lambda: messagebox.showerror("错误", "未获取到有效开路电压，自动采集终止")
                    )
                    return

                if ocv_stabilized:
                    tail = ocv_samples[-consec:]
                    ocv_val = sum(tail) / len(tail)
                    ocv_note = f"已稳定取最近 {len(tail)} 次均值"
                else:
                    ocv_val = ocv_samples[-1]
                    ocv_note = f"采样 {len(ocv_samples)} 次后仍波动，取最后一次读数"

                ocv_str = f"{ocv_val:.4f}"
                if self.auto_collect_start_time is None:
                    self.auto_collect_start_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                ok_ocv, count_ocv = self.data_manager.record_data("∞", ocv_str, "")
                if ok_ocv:
                    self.root.after(
                        0,
                        lambda c=count_ocv, v=ocv_str: (
                            self.data_panel.add_data_column(c, "∞", v, ""),
                            self.kpi_bar.update_ocv(v),
                        ),
                    )
                    logging.info("全自动采集已记录开路电压 (OCV): %s V（%s）", ocv_str, ocv_note)
                else:
                    logging.error("记录开路电压失败: %s", count_ocv)

                if self._stop_collecting:
                    return

                start_res = Config.AUTO_COLLECT_START_RESISTANCE
                min_res = Config.AUTO_COLLECT_MIN_RESISTANCE
                step = Config.RESISTANCE_STEP
                delta_v = Config.AUTO_COLLECT_DELTA_V

                ok_res, msg_res = self.device_controller.set_resistance(str(start_res))
                if not ok_res:
                    self.root.after(
                        0,
                        lambda m=msg_res: messagebox.showerror(
                            "错误", f"设置起始电阻 {start_res}Ω 失败: {m}"
                        ),
                    )
                    return
                self.root.after(0, lambda r=start_res: self.control_panel.update_value_display(r))

                on_ok, on_msg = self.device_controller.toggle_output("ON")
                if not on_ok:
                    self.root.after(
                        0, lambda m=on_msg: messagebox.showerror("错误", f"开启负载输出失败: {m}")
                    )
                    return
                self.root.after(0, lambda: self.control_panel.sync_output_ui(True))

                current_res = start_res
                last_recorded_voltage = None
                recorded_count = 0
                all_connected = True

                while current_res >= min_res and all_connected:
                    if self._stop_collecting:
                        self.root.after(0, lambda: logging.info("自动采集已被用户手动停止"))
                        break

                    success, msg = self.device_controller.set_resistance(str(int(current_res)))
                    if not success:
                        self.root.after(0, lambda m=msg: logging.error("设置电阻失败: %s", m))
                        break

                    self.root.after(
                        0, lambda r=current_res: self.control_panel.update_value_display(r)
                    )

                    for _ in range(5):
                        if self._stop_collecting:
                            break
                        time.sleep(0.2)
                    if self._stop_collecting:
                        self.root.after(0, lambda: logging.info("自动采集已被用户手动停止"))
                        break

                    measurements = self.device_controller.get_all_measurements(
                        default_resistance=str(int(current_res))
                    )
                    volt_success, voltage_str = measurements["voltage"]
                    curr_success, current_str = measurements["current"]

                    if not volt_success:
                        logging.error("获取电压失败: %s", voltage_str)
                        if not self.device_controller.dmm6500_connected:
                            all_connected = False
                            self.root.after(
                                0,
                                lambda: messagebox.showerror(
                                    "错误", "DMM6500 连接已断开，自动采集终止"
                                ),
                            )
                            break
                        current_res -= step
                        continue

                    try:
                        voltage_val = float(voltage_str)
                    except (ValueError, TypeError):
                        current_res -= step
                        continue

                    if curr_success:
                        try:
                            display_current = f"{float(current_str) * 1e6:.6f}"
                        except (ValueError, TypeError):
                            display_current = ""
                    else:
                        display_current = ""

                    display_voltage = f"{voltage_val:.4f}"
                    self.root.after(
                        0,
                        lambda v=display_voltage, i=display_current: self.kpi_bar.update_measurement(v, i),
                    )

                    is_last = (current_res - step) < min_res
                    should_record = should_record_auto_point(
                        voltage_val,
                        last_recorded_voltage,
                        delta_v=delta_v,
                        is_last=is_last,
                    )

                    if should_record:
                        if self.auto_collect_start_time is None:
                            self.auto_collect_start_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                        res_str = str(int(current_res))
                        success, count = self.data_manager.record_data(
                            res_str, display_voltage, display_current
                        )
                        if success:
                            last_recorded_voltage = voltage_val
                            recorded_count += 1
                            self.root.after(
                                0,
                                lambda c=count, r=res_str, v=display_voltage, i=display_current:
                                    self.data_panel.add_data_column(c, r, v, i),
                            )
                            logging.info(
                                "全自动采集记录: R=%dΩ, V=%sV, I=%sμA",
                                int(current_res), display_voltage, display_current,
                            )
                        else:
                            logging.error("全自动采集记录失败: %s", count)
                    else:
                        drop_v = (
                            last_recorded_voltage - voltage_val
                            if last_recorded_voltage is not None
                            else 0.0
                        )
                        logging.info(
                            "全自动采集跳过: R=%dΩ, V=%sV, ΔV=%.4fV (<%.2fV)",
                            int(current_res), display_voltage, drop_v, delta_v,
                        )

                    current_res -= step

                if current_res < min_res or not all_connected:
                    self.root.after(
                        0,
                        lambda n=recorded_count: logging.info(
                            "全自动采集已完成：OCV + %d 个带载点", n
                        ),
                    )

            except Exception as exc:
                logging.error("自动采集异常: %s", exc)
                self.root.after(
                    0, lambda err=str(exc): messagebox.showerror("错误", f"自动采集异常: {err}")
                )
            finally:
                self.is_collecting = False
                self._stop_collecting = False
                self.root.after(0, lambda: self._set_collecting_button_state(False))
                self.root.after(0, self._sync_trigger_button)

        threading.Thread(target=task, daemon=True).start()

    def save_to_csv(self):
        success, msg, filename = self.data_manager.save_to_csv()
        if success:
            if messagebox.askyesno("保存成功", f"{msg}\n是否打开文件？"):
                try:
                    if os.name == "nt":
                        os.startfile(filename)
                    else:
                        subprocess.call(["open", filename])
                except Exception as exc:
                    messagebox.showerror("错误", str(exc))
        else:
            messagebox.showerror("错误", msg)

    def on_closing(self):
        try:
            self.device_controller.disconnect_it8811()
            self.device_controller.disconnect_dmm6500()
            self.device_controller.disconnect_keysight_34461a()
        except Exception:
            pass

        if self.data_manager.data:
            if messagebox.askyesno("退出", "是否保存数据？"):
                self.save_to_csv()
        self.root.destroy()
