import tkinter as tk
from tkinter import ttk, messagebox
import threading
import logging
import os
import time
from datetime import datetime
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
from .theme import PRIMARY_BTN, WARN_BTN, apply_theme

class MainWindow:
    def __init__(self, root, device_controller, data_manager):
        self.root = root
        self.device_controller = device_controller
        self.data_manager = data_manager
        self.connection_manager = device_controller.connection_manager
        
        self.root.title(Config.WINDOW_TITLE)
        self.root.geometry(Config.WINDOW_GEOMETRY)
        apply_theme(self.root)
        
        self.is_collecting = False
        self._stop_collecting = False
        self.manual_mode = False
        self.auto_collect_start_time: str | None = None
        self._last_network_report = None
        self._guide_dialog = None

        self.create_widgets()
        self.setup_menu()
        
        # 启动扫描
        threading.Thread(target=self.scan_devices, daemon=True).start()
        
    def create_widgets(self):
        main_frame = ttk.Frame(self.root, padding="12", style="App.TFrame")
        main_frame.pack(fill=tk.BOTH, expand=True)
        
        # 1. 连接面板
        self.connection_panel = ConnectionPanel(
            main_frame,
            self.device_controller,
            on_connect_status_change=self.on_device_status_change,
            on_rescan=self.on_rescan_clicked,
            on_network_check=self.run_network_check,
            on_open_guide=self.open_connection_guide,
        )
        self.connection_panel.pack(fill=tk.X, pady=5)
        
        # 2. 数据采集：左半侧独留给「全自动采集」一个按钮，右侧为手动模式（含 IT8811 控制与手动触发）及开路电压
        trigger_frame = ttk.LabelFrame(main_frame, text="数据采集", padding="10")
        trigger_frame.pack(fill=tk.X, pady=5)

        trigger_frame.columnconfigure(0, weight=1)
        trigger_frame.columnconfigure(1, weight=0)
        trigger_frame.columnconfigure(2, weight=0)
        trigger_frame.rowconfigure(0, weight=1)

        left_auto_frame = ttk.Frame(trigger_frame)
        left_auto_frame.grid(row=0, column=0, sticky="nsew", padx=(8, 20), pady=4)

        self.auto_collect_button = tk.Button(
            left_auto_frame,
            text="▶ 全自动采集",
            command=self.on_auto_collect_clicked,
            padx=24,
            pady=14,
            **PRIMARY_BTN,
        )
        self.auto_collect_button.pack(expand=True)
        self.auto_collect_button.config(state=tk.DISABLED)

        ttk.Separator(trigger_frame, orient=tk.VERTICAL).grid(
            row=0, column=1, sticky="ns", pady=2
        )

        right_manual_frame = ttk.Frame(trigger_frame)
        right_manual_frame.grid(row=0, column=2, sticky="ns", padx=(20, 4), pady=2)

        manual_top_row = ttk.Frame(right_manual_frame)
        manual_top_row.pack(fill=tk.X, pady=(0, 8))

        self.manual_mode_button = ttk.Button(
            manual_top_row,
            text="手动模式",
            command=self.toggle_manual_mode,
        )
        self.manual_mode_button.pack(side=tk.LEFT)
        self.manual_mode_button.config(state=tk.DISABLED)

        self.ocv_button = ttk.Button(
            manual_top_row,
            text="测开路电压 (OCV)",
            command=self.measure_ocv,
        )
        self.ocv_button.pack(side=tk.RIGHT)
        self.ocv_button.config(state=tk.DISABLED)

        ttk.Separator(manual_top_row, orient=tk.VERTICAL).pack(
            side=tk.RIGHT, fill=tk.Y, padx=16, pady=2
        )

        # IT8811 控制面板与手动触发采集同属右侧手动模式区域（启动默认禁用，点击「手动模式」后启用）
        self.control_panel = ControlPanel(right_manual_frame, self.device_controller)
        self.control_panel.set_output_state_callback(self.on_output_state_changed)
        self.control_panel.pack(fill=tk.X)

        self.trigger_button = ttk.Button(
            self.control_panel.switch_frame,
            text="手动触发采集",
            width=12,
            command=self.manual_trigger,
        )
        self.trigger_button.pack(side=tk.RIGHT, padx=(8, 0))
        self.trigger_button.config(state=tk.DISABLED)
        
        # 3. 数据面板
        self.data_panel = DataPanel(
            main_frame,
            self.data_manager,
            on_upload_feishu=self.upload_to_feishu,
            on_open_feishu_settings=self.open_feishu_dialog,
        )
        self.data_panel.pack(fill=tk.BOTH, expand=True, pady=5)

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
        menubar.add_cascade(label="设置", menu=settings_menu)

        self.root.config(menu=menubar)
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)

        help_menu = tk.Menu(menubar, tearoff=0)
        help_menu.add_command(label="连接与组网指南...", command=self.open_connection_guide)
        help_menu.add_separator()
        help_menu.add_command(label="关于本软件...", command=self.open_about)
        menubar.add_cascade(label="帮助", menu=help_menu)

    def open_feishu_dialog(self):
        """打开飞书云文档同步设置对话框。"""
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
        """使用已保存的飞书配置直接上传当前测试数据。"""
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

        self.data_panel.feishu_upload_button.config(state=tk.DISABLED)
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
                    self.data_panel.feishu_upload_button.config(state=tk.NORMAL)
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
                    self.data_panel.feishu_upload_button.config(state=tk.NORMAL)
                    messagebox.showerror("上传飞书失败", err)

                self.root.after(0, _err)

        threading.Thread(target=task, daemon=True).start()

    def open_about(self):
        """打开「关于本软件」对话框。"""
        dlg = getattr(self, "_about_dialog", None)
        if dlg is not None and dlg.winfo_exists():
            dlg.lift()
            dlg.focus_force()
            return
        self._about_dialog = AboutDialog(self.root)

    def scan_devices(self):
        """启动时扫描并自动连接"""
        self._run_scan_and_connect(disconnect_first=False)

    def on_rescan_clicked(self):
        """用户点击重新扫描按钮"""
        threading.Thread(target=self.rescan_devices, daemon=True).start()

    def rescan_devices(self):
        """先断开已连接设备，再重新扫描并自动连接"""
        self._run_scan_and_connect(disconnect_first=True)

    def _run_scan_and_connect(self, disconnect_first=False):
        """统一流程：可选断开 → 扫描 → 自动连接（单一决策点，无双重触发）"""
        if not disconnect_first:
            self.root.after(0, lambda: self.connection_panel.status_label.config(
                text="正在扫描设备...", foreground="orange"
            ))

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
            # Phase 0: 先检查本机网络配置（确保处于可用局域网）
            net_report = check_local_network()
            self._last_network_report = net_report
            if net_report.status != "ok":
                logging.warning("本机网络自检提示: %s", net_report.summary)
                self.root.after(0, lambda r=net_report: (
                    self.connection_panel.status_label.config(
                        text=f"{r.summary}，正在扫描设备...", foreground="orange"
                    ),
                    self.connection_panel.set_guide_alert(True, r.summary),
                ))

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

                self.connection_panel.status_label.config(
                    text="正在连接设备...", foreground="orange"
                )

                def on_connect(device_key, success, msg):
                    self.root.after(0, lambda: self._update_device_status(
                        device_key, success, msg
                    ))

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

                    def report_status():
                        if connected_count == total and all_three:
                            msg = f"所有设备已连接 ({connected_count}/3)"
                            self.connection_panel.on_scan_complete(True, msg, show_guide_hint=False)
                        elif connected_count > 0:
                            msg = f"部分设备已连接 ({connected_count}/3)"
                            self.connection_panel.on_scan_complete(True, msg, show_guide_hint=True)
                        else:
                            msg = "设备连接失败，请检查网络与接线后重试"
                            self.connection_panel.on_scan_complete(False, msg, show_guide_hint=True)

                    self.root.after(0, report_status)

                threading.Thread(target=do_auto_connect, daemon=True).start()

            self.root.after(0, phase2_connect)

        except Exception as e:
            logging.error(f"{action_label}失败: {e}")
            self.root.after(0, lambda err=str(e): self.connection_panel.on_scan_complete(
                False, f"{action_label}失败: {err}"
            ))

    def run_network_check(self):
        """手动触发本机网络配置自检并打开结果指南。"""
        self.connection_panel.status_label.config(text="正在检查本机网络...", foreground="orange")

        def task():
            report = check_local_network()
            self._last_network_report = report

            def _done():
                color = {"ok": "green", "warning": "orange", "error": "red"}.get(report.status, "gray")
                self.connection_panel.status_label.config(text=report.summary, foreground=color)
                self.connection_panel.set_guide_alert(report.status != "ok", report.summary)
                self.open_connection_guide()

            self.root.after(0, _done)

        threading.Thread(target=task, daemon=True).start()

    def open_connection_guide(self):
        """打开图形化连接与局域网组网指南弹窗。"""
        if self._guide_dialog is not None and self._guide_dialog.winfo_exists():
            self._guide_dialog.lift()
            self._guide_dialog.focus_force()
            self._guide_dialog.refresh_network_check()
            return
        self._guide_dialog = ConnectionGuideDialog(
            self.root,
            controller=self.device_controller,
            network_report=self._last_network_report,
            dut_kind="solar",
            wiring_hint="最少 3 台仪器：网线接同一交换机，IT8811 用 USB 接电脑（太阳能板 I-V 测量）",
            on_rescan=self.on_rescan_clicked,
        )

    def on_output_state_changed(self, is_on: bool):
        """输出状态变化回调（来自 ControlPanel）"""
        if not is_on and self.is_collecting:
            self.stop_auto_collect()
        self._sync_trigger_button()

    def _set_collecting_button_state(self, collecting: bool):
        """切换全自动采集按钮外观为「开始 / 停止」。"""
        if collecting:
            self.auto_collect_button.config(
                text="■ 停止采集",
                **{k: WARN_BTN[k] for k in ("bg", "fg", "activebackground", "activeforeground", "highlightthickness", "highlightbackground")},
                state=tk.NORMAL,
            )
        else:
            self.auto_collect_button.config(
                text="▶ 全自动采集",
                **{k: PRIMARY_BTN[k] for k in ("bg", "fg", "activebackground", "activeforeground")},
                highlightthickness=0,
            )

    def on_auto_collect_clicked(self):
        if self.is_collecting:
            self.stop_auto_collect()
        else:
            self.auto_collect()

    def toggle_manual_mode(self):
        """切换手动模式：启用/禁用 IT8811 手动控制与手动触发采集。"""
        if self.is_collecting:
            return
        if not self.device_controller.it8811_connected:
            return
        self.manual_mode = not self.manual_mode
        logging.info("已%s手动模式", "进入" if self.manual_mode else "退出")
        self._sync_trigger_button()

    def _sync_trigger_button(self):
        """统一同步采集按钮与 IT8811 手动控制状态。

        - 全自动采集：三台设备均已连接即可直接启动（默认模式）
        - 手动模式按钮：IT8811 已连接且未在采集中即可切换
        - IT8811 控制面板：仅在「手动模式」开启且 IT8811 已连接时启用
        - 手动触发采集：手动模式已开启 + 三台设备均已连接 + 输出 ON
        - 测开路电压 (OCV)：DMM6500 已连接即可
        """
        it8811_ok = self.device_controller.it8811_connected
        dmm_ok = self.device_controller.dmm6500_connected
        all_connected = it8811_ok and dmm_ok and self.device_controller.keysight_34461a_connected
        output_on = self.control_panel.output_state == "ON"

        if not it8811_ok and self.manual_mode:
            self.manual_mode = False

        # IT8811 手动控制面板仅在手动模式下启用
        if it8811_ok and self.manual_mode and not self.is_collecting:
            self.control_panel.config(text="IT8811 手动控制（已启用）")
            self.control_panel.enable_controls()
        else:
            self.control_panel.config(text="IT8811 手动控制（点击「手动模式」启用）")
            self.control_panel.disable_controls()

        self.manual_mode_button.config(
            text="手动模式 ✓" if self.manual_mode else "手动模式",
            state=tk.NORMAL if (it8811_ok and not self.is_collecting) else tk.DISABLED,
        )
        self.trigger_button.config(
            state=tk.NORMAL if (all_connected and self.manual_mode and output_on and not self.is_collecting) else tk.DISABLED
        )
        if not self.is_collecting:
            self.auto_collect_button.config(state=tk.NORMAL if all_connected else tk.DISABLED)
        self.ocv_button.config(state=tk.NORMAL if (dmm_ok and not self.is_collecting) else tk.DISABLED)

    def measure_ocv(self):
        """测开路电压 (OCV)：自动断开 IT8811 负载，读取 DMM6500 电压并记为 ∞。"""
        if self.is_collecting:
            return
        if not self.device_controller.dmm6500_connected:
            messagebox.showerror("错误", "请先连接 DMM6500 万用表")
            return

        self.is_collecting = True
        self.ocv_button.config(state=tk.DISABLED)
        self.trigger_button.config(state=tk.DISABLED)
        self.manual_mode_button.config(state=tk.DISABLED)
        self.auto_collect_button.config(state=tk.DISABLED)

        def task():
            try:
                # 若 IT8811 已连接，先强制断开负载确保是开路状态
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

                    def _sync_off_ui():
                        self.control_panel.output_state = "OFF"
                        self.control_panel.output_var.set(False)
                        self.control_panel.output_switch.config(text="OFF")

                    self.root.after(0, _sync_off_ui)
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
                        lambda c=count, v=voltage_str: self.data_panel.add_data_column(
                            c, "∞", v, ""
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
        """设备连接状态变化：默认不自动开启 IT8811 手动控制，由「手动模式」显式控制。"""
        if device_type == 'it8811' and not connected:
            self.manual_mode = False
        self._sync_trigger_button()

    def _update_device_status(self, device_key, success, msg):
        """统一的设备状态更新（供 scan_devices 和 rescan_devices 共用）"""
        self.connection_panel.set_device_status(device_key, success, msg)
        self.on_device_status_change(device_key, success)

    def manual_trigger(self):
        if self.is_collecting:
            return
        self.is_collecting = True
        
        # 禁用按钮
        self.trigger_button.config(state=tk.DISABLED)
        self.manual_mode_button.config(state=tk.DISABLED)
        self.auto_collect_button.config(state=tk.DISABLED)
        self.ocv_button.config(state=tk.DISABLED)
        
        def task():
            try:
                # 检查控件是否存在 (防止窗口关闭后触发)
                try:
                    default_res = self.control_panel.value_entry.get()
                except AttributeError:
                    default_res = "7500" # 默认值

                # 并行获取所有数据
                measurements = self.device_controller.get_all_measurements(
                    default_resistance=default_res
                )
                
                res_success, resistance = measurements['resistance']
                volt_success, voltage = measurements['voltage']
                curr_success, current = measurements['current']
                
                # 如果电阻获取失败，使用默认值
                if not res_success and not resistance:
                    resistance = default_res

                if not volt_success: 
                    self.root.after(0, lambda: messagebox.showerror("错误", f"获取电压失败: {voltage}"))
                    return

                # 格式化电流
                if curr_success:
                    try:
                        val = float(current) * 1e6
                        current = f"{val:.6f}"
                    except: pass
                else:
                    current = ""
                
                # 格式化电压
                try:
                    val = float(voltage)
                    voltage = f"{val:.4f}"
                except: pass
                
                # 记录数据
                success, count = self.data_manager.record_data(resistance, voltage, current)
                if success:
                    self.root.after(0, lambda: self.data_panel.add_data_column(count, resistance, voltage, current))
                    logging.info(f"采集成功: R={resistance}, V={voltage}, I={current}")
                else:
                    logging.error(f"记录失败: {count}")

            except Exception as e:
                logging.error(f"触发失败: {e}")
            finally:
                self.is_collecting = False
                self.root.after(0, self._sync_trigger_button)
        
        # 使用持久化的线程池或单独线程（这里暂时保持单独线程，因为 threading.Thread 开销相对 VISA I/O 较小）
        # 如果频繁触发，建议在 MainWindow __init__ 中 self.executor = ThreadPoolExecutor(max_workers=1)
        threading.Thread(target=task, daemon=True).start()

    def stop_auto_collect(self):
        """请求停止自动采集"""
        self._stop_collecting = True
        logging.info("用户请求停止自动采集")

    def _sync_output_switch_ui(self, is_on: bool):
        state = "ON" if is_on else "OFF"
        self.control_panel.output_state = state
        self.control_panel.output_var.set(is_on)
        self.control_panel.output_switch.config(text=state)

    def auto_collect(self):
        """全自动采集：
        1. 先断开负载，连续采样开路电压直至稳定，记录为 ∞；
        2. 开启负载并从 7500Ω 开始按步长递减至 100Ω，起点/终点必记，其余每降低 ΔV（默认0.1V）记录一次。
        """
        if self.is_collecting:
            return
        self.is_collecting = True
        self._stop_collecting = False
        self.auto_collect_start_time = None

        # 检查设备是否全部连接
        if not (self.device_controller.it8811_connected and
                self.device_controller.dmm6500_connected and
                self.device_controller.keysight_34461a_connected):
            messagebox.showerror("错误", "请先连接所有设备")
            self.is_collecting = False
            return

        # 退出手动模式并禁用其它触发按钮，将全自动按钮切换为「■ 停止采集」
        self.manual_mode = False
        self.trigger_button.config(state=tk.DISABLED)
        self.manual_mode_button.config(state=tk.DISABLED)
        self.ocv_button.config(state=tk.DISABLED)
        self.control_panel.disable_controls()
        self._set_collecting_button_state(True)

        def task():
            try:
                # ── 阶段 1：断开负载并连续采样开路电压（OCV）直至稳定 ──
                off_ok, off_msg = self.device_controller.toggle_output("OFF")
                if not off_ok:
                    self.root.after(
                        0, lambda m=off_msg: messagebox.showerror("错误", f"断开负载测开路电压失败: {m}")
                    )
                    return
                self.root.after(0, lambda: self._sync_output_switch_ui(False))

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
                        logging.warning(f"开路电压采样失败: {volt_raw}")
                        continue
                    try:
                        ocv_samples.append(float(volt_raw))
                    except (ValueError, TypeError):
                        continue
                    if is_ocv_stabilized(ocv_samples, consecutive=consec, tolerance_v=tol_v):
                        ocv_stabilized = True
                        logging.info(f"开路电压已稳定（共采样 {len(ocv_samples)} 次）")
                        break

                if not ocv_samples:
                    self.root.after(0, lambda: messagebox.showerror("错误", "未获取到有效开路电压，自动采集终止"))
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
                        lambda c=count_ocv, v=ocv_str: self.data_panel.add_data_column(c, "∞", v, ""),
                    )
                    logging.info(f"全自动采集已记录开路电压 (OCV): {ocv_str} V（{ocv_note}）")
                else:
                    logging.error(f"记录开路电压失败: {count_ocv}")

                if self._stop_collecting:
                    return

                # ── 阶段 2：先设 7500Ω 再开启负载，逐档递减至 100Ω ──
                start_res = Config.AUTO_COLLECT_START_RESISTANCE
                min_res = Config.AUTO_COLLECT_MIN_RESISTANCE
                step = Config.RESISTANCE_STEP
                delta_v = Config.AUTO_COLLECT_DELTA_V

                ok_res, msg_res = self.device_controller.set_resistance(str(start_res))
                if not ok_res:
                    self.root.after(0, lambda m=msg_res: messagebox.showerror("错误", f"设置起始电阻 {start_res}Ω 失败: {m}"))
                    return
                self.root.after(0, lambda r=start_res: self.control_panel.update_value_display(r))

                on_ok, on_msg = self.device_controller.toggle_output("ON")
                if not on_ok:
                    self.root.after(0, lambda m=on_msg: messagebox.showerror("错误", f"开启负载输出失败: {m}"))
                    return
                self.root.after(0, lambda: self._sync_output_switch_ui(True))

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
                        self.root.after(0, lambda m=msg: logging.error(f"设置电阻失败: {m}"))
                        break

                    self.root.after(0, lambda r=current_res: self.control_panel.update_value_display(r))

                    # 等待 1 秒（每0.2s检查一次停止标志，提升响应速度）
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

                    volt_success, voltage_str = measurements['voltage']
                    curr_success, current_str = measurements['current']

                    if not volt_success:
                        logging.error(f"获取电压失败: {voltage_str}")
                        if not self.device_controller.dmm6500_connected:
                            all_connected = False
                            self.root.after(0, lambda: messagebox.showerror("错误", "DMM6500 连接已断开，自动采集终止"))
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
                                f"全自动采集记录: R={int(current_res)}Ω, V={display_voltage}V, I={display_current}μA"
                            )
                        else:
                            logging.error(f"全自动采集记录失败: {count}")
                    else:
                        drop_v = last_recorded_voltage - voltage_val if last_recorded_voltage is not None else 0.0
                        logging.info(
                            f"全自动采集跳过: R={int(current_res)}Ω, V={display_voltage}V, ΔV={drop_v:.4f}V (<{delta_v:.2f}V)"
                        )

                    current_res -= step

                if current_res < min_res or not all_connected:
                    self.root.after(
                        0,
                        lambda n=recorded_count: logging.info(
                            f"全自动采集已完成：OCV + {n} 个带载点"
                        ),
                    )

            except Exception as e:
                logging.error(f"自动采集异常: {e}")
                self.root.after(0, lambda err=str(e): messagebox.showerror("错误", f"自动采集异常: {err}"))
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
                    if os.name == 'nt':
                        os.startfile(filename)
                    else:
                        subprocess.call(['open', filename])
                except Exception as e:
                    messagebox.showerror("错误", str(e))
        else:
            messagebox.showerror("错误", msg)

    def on_closing(self):
        # 确保设备正确断开连接
        try:
            self.device_controller.disconnect_it8811()
            self.device_controller.disconnect_dmm6500()
            self.device_controller.disconnect_keysight_34461a()
        except:
            pass
            
        if self.data_manager.data:
            if messagebox.askyesno("退出", "是否保存数据？"):
                self.save_to_csv()
        self.root.destroy()
