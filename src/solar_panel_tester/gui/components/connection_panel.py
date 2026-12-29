import tkinter as tk
from tkinter import ttk, messagebox
import threading
import logging

class ConnectionPanel(ttk.LabelFrame):
    def __init__(self, master, controller, on_connect_status_change=None, on_rescan=None,
                 on_network_check=None, on_open_guide=None):
        super().__init__(master, text="设备连接", padding="10")
        self.controller = controller
        self.on_connect_status_change = on_connect_status_change
        self.on_rescan = on_rescan  # 重新扫描回调
        self.on_network_check = on_network_check  # 网络自检回调
        self.on_open_guide = on_open_guide  # 打开图形化连接指南回调

        self.device_info = {}

        self.connecting_status = {
            'it8811': False,
            'dmm6500': False,
            'keysight': False
        }

        self.create_widgets()
    
    def _set_connecting(self, device_key, is_connecting):
        """设置连接中状态"""
        self.connecting_status[device_key] = is_connecting
        # 可以根据需要在界面上禁用按钮等

    def rescan_devices(self):
        """手动触发重新扫描"""
        if self.on_rescan:
            self.rescan_button.config(state=tk.DISABLED)
            self.status_label.config(text="扫描中...", foreground="orange")
            for key in ['it8811', 'dmm6500', 'keysight']:
                status_label_attr = f'{key}_status'
                if key == 'keysight':
                    status_label_attr = 'keysight_status'
                status_label = getattr(self, status_label_attr, None)
                if status_label:
                    status_label.config(text="扫描中...", foreground="orange")
            self.on_rescan()

    def create_widgets(self):
        # IT8811
        self.it8811_frame = ttk.Frame(self)
        self.it8811_frame.pack(fill=tk.X, pady=5)
        ttk.Label(self.it8811_frame, text="IT8811资源:", width=15).pack(side=tk.LEFT, padx=5)
        self.it8811_resource = ttk.Combobox(self.it8811_frame, width=30)
        self.it8811_resource.pack(side=tk.LEFT, padx=5)
        self.it8811_button = ttk.Button(self.it8811_frame, text="连接", command=self.connect_it8811)
        self.it8811_button.pack(side=tk.LEFT, padx=5)
        self.it8811_status = ttk.Label(self.it8811_frame, text="未连接", foreground="red")
        self.it8811_status.pack(side=tk.LEFT, padx=5)

        # DMM6500
        self.dmm6500_frame = ttk.Frame(self)
        self.dmm6500_frame.pack(fill=tk.X, pady=5)
        ttk.Label(self.dmm6500_frame, text="DMM6500资源:", width=15).pack(side=tk.LEFT, padx=5)
        self.dmm6500_resource = ttk.Combobox(self.dmm6500_frame, width=30)
        self.dmm6500_resource.pack(side=tk.LEFT, padx=5)
        self.dmm6500_button = ttk.Button(self.dmm6500_frame, text="连接", command=self.connect_dmm6500)
        self.dmm6500_button.pack(side=tk.LEFT, padx=5)
        self.dmm6500_status = ttk.Label(self.dmm6500_frame, text="未连接", foreground="red")
        self.dmm6500_status.pack(side=tk.LEFT, padx=5)

        # KEYSIGHT 34461A
        self.keysight_frame = ttk.Frame(self)
        self.keysight_frame.pack(fill=tk.X, pady=5)
        ttk.Label(self.keysight_frame, text="KEYSIGHT资源:", width=15).pack(side=tk.LEFT, padx=5)
        self.keysight_resource = ttk.Combobox(self.keysight_frame, width=30)
        self.keysight_resource.pack(side=tk.LEFT, padx=5)
        self.keysight_button = ttk.Button(self.keysight_frame, text="连接", command=self.connect_keysight)
        self.keysight_button.pack(side=tk.LEFT, padx=5)
        self.keysight_status = ttk.Label(self.keysight_frame, text="未连接", foreground="red")
        self.keysight_status.pack(side=tk.LEFT, padx=5)

        # 添加重新扫描按钮（放在底部）
        action_frame = ttk.Frame(self)
        action_frame.pack(fill=tk.X, pady=(10, 0))

        self.rescan_button = ttk.Button(
            action_frame,
            text="重新扫描设备",
            command=self.rescan_devices
        )
        self.rescan_button.pack(side=tk.LEFT, padx=5)

        self.net_check_button = ttk.Button(
            action_frame,
            text="网络自检",
            command=self._on_net_check_clicked
        )
        self.net_check_button.pack(side=tk.LEFT, padx=(0, 5))

        self.status_label = ttk.Label(action_frame, text="就绪", foreground="gray")
        self.status_label.pack(side=tk.LEFT, padx=10)

        # 右侧图形化连接与组网指南入口（链接样式，连接异常时高亮提醒）
        self.guide_link = tk.Label(
            action_frame,
            text="连接与组网指南 ?",
            foreground="#2563EB",
            cursor="hand2",
            font=("Microsoft YaHei UI", 9, "underline"),
        )
        self.guide_link.pack(side=tk.RIGHT, padx=5)
        self.guide_link.bind("<Button-1>", lambda e: self._on_guide_clicked())

    def _on_net_check_clicked(self):
        if self.on_network_check:
            self.on_network_check()

    def _on_guide_clicked(self):
        if self.on_open_guide:
            self.on_open_guide()

    def set_guide_alert(self, has_issue: bool, tooltip: str = ""):
        """根据连接或网络状态切换右侧指南链接的高亮样式。"""
        if has_issue:
            self.guide_link.config(
                text="⚠ 连接有问题？查看接线与组网指南",
                foreground="#C2410C",
            )
        else:
            self.guide_link.config(
                text="连接与组网指南 ?",
                foreground="#2563EB",
            )
        if tooltip:
            self._set_tooltip(self.guide_link, tooltip)

    def update_device_list(self, device_list, device_info, it8811_dev, dmm_dev, keysight_dev):
        self.device_info = device_info
        
        self.it8811_resource['values'] = device_list
        self.dmm6500_resource['values'] = device_list
        self.keysight_resource['values'] = device_list
        
        if it8811_dev: self.it8811_resource.set(it8811_dev)
        if dmm_dev: self.dmm6500_resource.set(dmm_dev)
        if keysight_dev: self.keysight_resource.set(keysight_dev)

    def connect_it8811(self):
        """连接IT8811（非阻塞式）"""
        if self.controller.it8811_connected:
             self.disconnect_it8811()
             return

        if self.connecting_status['it8811']:
            logging.info("IT8811 正在连接中，跳过重复请求")
            return
            
        selected_text = self.it8811_resource.get()
        if not selected_text:
            messagebox.showwarning("警告", "请选择IT8811资源")
            return
        
        resource = self.device_info.get(selected_text, selected_text)
        
        self._set_connecting('it8811', True)
        self.it8811_status.config(text="连接中...", foreground="orange")
        self.it8811_button.config(state=tk.DISABLED)
        
        def task():
            try:
                success, msg = self.controller.connect_it8811(resource)
                self.after(0, lambda: self._on_it8811_connect_result(success, msg))
            except Exception as e:
                self.after(0, lambda: self._on_it8811_connect_result(False, str(e)))
        
        threading.Thread(target=task, daemon=True).start()

    def _on_it8811_connect_result(self, success, msg):
        self._set_connecting('it8811', False)
        self.it8811_button.config(state=tk.NORMAL)
        
        if success:
            self.it8811_status.config(text="已连接", foreground="green")
            self.it8811_button.config(text="断开")
            logging.info(msg)
        else:
            self.it8811_status.config(text="错误", foreground="red")
            self._set_tooltip(self.it8811_status, msg)
            logging.error(msg)
        
        if self.on_connect_status_change:
            self.on_connect_status_change('it8811', success)

    def _set_tooltip(self, widget, text):
        """为 widget 设置悬停提示"""
        if hasattr(widget, '_tooltip') and widget._tooltip:
            widget._tooltip.text = text
        else:
            widget._tooltip = ToolTip(widget, text)

    def disconnect_it8811(self):
        self.it8811_status.config(text="断开中...", foreground="orange")
        def task():
            try:
                success, msg = self.controller.disconnect_it8811()
                self.after(0, lambda: self._on_it8811_disconnect_result(success, msg))
            except Exception as e:
                self.after(0, lambda: self._on_it8811_disconnect_result(False, str(e)))
        threading.Thread(target=task, daemon=True).start()

    def _on_it8811_disconnect_result(self, success, msg):
        if success:
            self.it8811_status.config(text="未连接", foreground="red")
            self.it8811_button.config(text="连接")
            logging.info(msg)
        else:
            self.it8811_status.config(text="已连接", foreground="green")
            messagebox.showerror("错误", msg)
            logging.error(msg)
            
        if self.on_connect_status_change:
            self.on_connect_status_change('it8811', not success)

    def connect_dmm6500(self):
        if self.controller.dmm6500_connected:
             self.disconnect_dmm6500()
             return

        if self.connecting_status['dmm6500']:
            logging.info("DMM6500 正在连接中，跳过重复请求")
            return

        selected_text = self.dmm6500_resource.get()
        if not selected_text:
            messagebox.showwarning("警告", "请选择DMM6500资源")
            return
        
        resource = self.device_info.get(selected_text, selected_text)
        
        self._set_connecting('dmm6500', True)
        self.dmm6500_status.config(text="连接中...", foreground="orange")
        self.dmm6500_button.config(state=tk.DISABLED)
        
        def task():
            try:
                success, msg = self.controller.connect_dmm6500(resource)
                self.after(0, lambda: self._on_dmm_connect_result(success, msg))
            except Exception as e:
                self.after(0, lambda: self._on_dmm_connect_result(False, str(e)))
        
        threading.Thread(target=task, daemon=True).start()

    def _on_dmm_connect_result(self, success, msg):
        self._set_connecting('dmm6500', False)
        self.dmm6500_button.config(state=tk.NORMAL)
        
        if success:
            self.dmm6500_status.config(text="已连接", foreground="green")
            self.dmm6500_button.config(text="断开")
            logging.info(msg)
        else:
            self.dmm6500_status.config(text="错误", foreground="red")
            self._set_tooltip(self.dmm6500_status, msg)
            logging.error(msg)
        
        if self.on_connect_status_change:
            self.on_connect_status_change('dmm6500', success)

    def disconnect_dmm6500(self):
        self.dmm6500_status.config(text="断开中...", foreground="orange")
        def task():
            try:
                success, msg = self.controller.disconnect_dmm6500()
                self.after(0, lambda: self._on_dmm_disconnect_result(success, msg))
            except Exception as e:
                self.after(0, lambda: self._on_dmm_disconnect_result(False, str(e)))
        threading.Thread(target=task, daemon=True).start()

    def _on_dmm_disconnect_result(self, success, msg):
        if success:
            self.dmm6500_status.config(text="未连接", foreground="red")
            self.dmm6500_button.config(text="连接")
            logging.info(msg)
        else:
            self.dmm6500_status.config(text="已连接", foreground="green")
            messagebox.showerror("错误", msg)
            logging.error(msg)
            
        if self.on_connect_status_change:
            self.on_connect_status_change('dmm6500', not success)

    def connect_keysight(self):
        if self.controller.keysight_34461a_connected:
             self.disconnect_keysight()
             return

        if self.connecting_status['keysight']:
            logging.info("KEYSIGHT 正在连接中，跳过重复请求")
            return

        selected_text = self.keysight_resource.get()
        if not selected_text:
            messagebox.showwarning("警告", "请选择KEYSIGHT资源")
            return
        
        resource = self.device_info.get(selected_text, selected_text)
        
        self._set_connecting('keysight', True)
        self.keysight_status.config(text="连接中...", foreground="orange")
        self.keysight_button.config(state=tk.DISABLED)
        
        def task():
            try:
                success, msg = self.controller.connect_keysight_34461a(resource)
                self.after(0, lambda: self._on_keysight_connect_result(success, msg))
            except Exception as e:
                self.after(0, lambda: self._on_keysight_connect_result(False, str(e)))
        
        threading.Thread(target=task, daemon=True).start()

    def _on_keysight_connect_result(self, success, msg):
        self._set_connecting('keysight', False)
        self.keysight_button.config(state=tk.NORMAL)
        
        if success:
            self.keysight_status.config(text="已连接", foreground="green")
            self.keysight_button.config(text="断开")
            logging.info(msg)
        else:
            self.keysight_status.config(text="错误", foreground="red")
            self._set_tooltip(self.keysight_status, msg)
            logging.error(msg)
        
        if self.on_connect_status_change:
            self.on_connect_status_change('keysight', success)

    def disconnect_keysight(self):
        self.keysight_status.config(text="断开中...", foreground="orange")
        def task():
            try:
                success, msg = self.controller.disconnect_keysight_34461a()
                self.after(0, lambda: self._on_keysight_disconnect_result(success, msg))
            except Exception as e:
                self.after(0, lambda: self._on_keysight_disconnect_result(False, str(e)))
        threading.Thread(target=task, daemon=True).start()

    def _on_keysight_disconnect_result(self, success, msg):
        if success:
            self.keysight_status.config(text="未连接", foreground="red")
            self.keysight_button.config(text="连接")
            logging.info(msg)
        else:
            self.keysight_status.config(text="已连接", foreground="green")
            messagebox.showerror("错误", msg)
            logging.error(msg)
            
        if self.on_connect_status_change:
            self.on_connect_status_change('keysight', not success)

    def set_device_status(self, device_key, success, msg=""):
        """统一更新单个设备的连接状态（供外部自动连接流程调用）"""
        status_map = {
            'it8811': ('it8811_status', 'it8811_button', 'it8811'),
            'dmm6500': ('dmm6500_status', 'dmm6500_button', 'dmm6500'),
            'keysight_34461a': ('keysight_status', 'keysight_button', 'keysight'),
        }
        config = status_map.get(device_key)
        if not config:
            return

        status_attr, button_attr, connecting_key = config
        status_label = getattr(self, status_attr)
        button = getattr(self, button_attr)

        if success:
            status_label.config(text="已连接", foreground="green")
            button.config(text="断开")
        else:
            status_label.config(text="错误", foreground="red")
            self._set_tooltip(status_label, msg)

        self._set_connecting(connecting_key, False)
        button.config(state=tk.NORMAL)

    def on_scan_complete(self, success=True, message="扫描完成", show_guide_hint=None):
        """扫描完成后的 UI 更新"""
        self.rescan_button.config(state=tk.NORMAL)
        self.status_label.config(
            text=message,
            foreground="green" if success else "red"
        )
        if show_guide_hint is None:
            show_guide_hint = not success
        self.set_guide_alert(show_guide_hint, message if show_guide_hint else "")


class ToolTip:
    """简单悬停提示组件"""
    def __init__(self, widget, text):
        self.widget = widget
        self.text = text
        self.tip_window = None
        widget.bind('<Enter>', self.show, add='+')
        widget.bind('<Leave>', self.hide, add='+')
        widget.bind('<ButtonPress>', self.hide, add='+')

    def show(self, event=None):
        if self.tip_window or not self.text:
            return
        x = self.widget.winfo_rootx() + 20
        y = self.widget.winfo_rooty() + 20
        self.tip_window = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        label = tk.Label(tw, text=self.text, justify=tk.LEFT,
                         background="#ffffe0", relief=tk.SOLID,
                         borderwidth=1, wraplength=300)
        label.pack()

    def hide(self, event=None):
        if self.tip_window:
            self.tip_window.destroy()
            self.tip_window = None
