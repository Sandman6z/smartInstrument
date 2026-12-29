[English](README.en.md) | 中文

# 太阳能板自动化测试工具 (Solar Panel Tester)

面向太阳能板电性能（I-V / 功率特性）测试的 Tkinter 桌面工具，通过 PyVISA 控制 ITECH IT8811 电子负载，使用 Keithley DMM6500 和 Keysight 34461A 采集电压与电流，并将测量结果导出为 CSV。

## 安装与启动

- 下载 Windows 可执行文件：见 [GitHub Releases](https://github.com/Sandman6z/smartInstrument/releases)。
- 从源码运行：需要带 Tkinter 的 Python；CI 使用 Windows 和 Python 3.11 检查普通安装。
- 无论用哪种方式运行，连接仪器的电脑都需要安装 VISA 后端，例如 [NI-VISA](https://www.ni.com/zh-cn/support/downloads/drivers/download.ni-visa.html) 或 Keysight IO Libraries。Windows EXE 不包含这些驱动。

在仓库根目录执行（二选一）：

```bash
# uv（按锁文件安装运行依赖）
uv sync --locked --no-dev
uv run --locked --no-dev solar-panel-tester
```

```bash
# pip（建议在已激活的虚拟环境中执行）
python -m pip install .
python -m solar_panel_tester
```

## 操作流程

1. 启动后，应用会扫描 VISA 资源并尝试连接识别到的设备；同一设备有多个连接方式时优先使用 LAN。未自动连接时，可从下拉列表选择地址后手动连接。
2. 三台仪器连接后，默认可直接点击左侧「**▶ 全自动采集**」：自动先断开负载采集稳定开路电压（OCV，记为 `∞`；最多采样 10 次，连续 3 次波动 ≤ 2 mV 取均值，否则取末次读数），再从 `7500 Ω` 按 `100 Ω` 步长递减至 `100 Ω`（起点/终点必记，其余每降低 `0.10 V` 记录一次）。
3. 如需手动控制，点击右侧「**手动模式**」启用 IT8811 控制面板与「手动触发采集」，也可单独点击「测开路电压 (OCV)」记录开路电压。
4. 数据在「数据记录」表格内横向展开。可从「文件 → 保存数据到CSV」本地导出，或在「设置 → 飞书云文档设置...」配置应用凭证后点击「上传到飞书」，按 `DUT1` / 最大编号 `+1`、间隔 5 空行、统一 4 位小数与降序电阻追加写入，并自动补全功率与单位面积功率公式。

## 打包与发布

在 Windows 的仓库根目录执行：

```bash
uv sync --locked --group dev
uv run --locked python scripts/build_nuitka.py  # dist_nuitka/SolarPanelTester.exe
```

正式发布使用 Nuitka。首次打包可能需要下载 C 编译工具。发布流程见 [RELEASE.md](RELEASE.md)，模块边界和维护检查见 [工程架构](docs/architecture.md)。

## 故障排除

- **设备未找到或连接失败**：确认 VISA 后端已安装、仪器在线、USB 或 LAN 连接可用。默认识别和探测配置见 [`config.py`](src/solar_panel_tester/config.py)。
- **无法采集**：检查三台仪器的连接状态以及 IT8811 输入状态。
- **无法导出**：确认启动时的工作目录可写。运行日志位于该目录下的 `logs/`。

## 许可证

[GNU GPL v3](LICENSE)。
