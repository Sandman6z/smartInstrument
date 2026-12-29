import os
import sys

import customtkinter as ctk

# 确保可以直接运行此文件
if __name__ == "__main__":
    PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    sys.path.insert(0, os.path.join(PROJECT_ROOT, "src"))
    from solar_panel_tester import setup_logging
    from solar_panel_tester.data.manager import DataManager
    from solar_panel_tester.device.controller import DeviceController
    from solar_panel_tester.gui.main_window import MainWindow
    from solar_panel_tester.gui.theme import load_theme_mode
else:
    from . import setup_logging
    from .data.manager import DataManager
    from .device.controller import DeviceController
    from .gui.main_window import MainWindow
    from .gui.theme import load_theme_mode


def main():
    setup_logging()
    ctk.set_appearance_mode(load_theme_mode())
    ctk.set_default_color_theme("blue")
    root = ctk.CTk()

    device_controller = DeviceController()
    data_manager = DataManager()

    app = MainWindow(root, device_controller, data_manager)
    root.mainloop()


if __name__ == "__main__":
    main()
