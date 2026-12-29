class Config:
    """应用配置类"""
    
    # IT8811默认配置
    IT8811_DEFAULT_RESISTANCE = "1000"  # 默认电阻值（Ω）
    IT8811_DEFAULT_OUTPUT = "OFF"  # 默认输出状态
    
    # DMM6500默认配置
    DMM6500_DEFAULT_MODE = "VOLT:DC"  # 默认测量模式
    
    # 应用标识（用于本地缓存目录 %LOCALAPPDATA%\<APP_ID>）
    APP_ID = "solar-panel-tester"

    # 设备标识
    IT8811_USB_ID = "0x2EC7::0x8800"

    # 局域网仪器自动发现（不依赖固定 IP）
    LAN_SUBNETS = []            # 留空 = 自动扫描本机所在的每个 /24 网段；也可指定如 ["192.168.1.0/24"]
    LAN_EXTRA_HOSTS = []        # 不在本机网段内的仪器 IP，可在此补充
    LAN_PORT_TIMEOUT_S = 0.5    # 端口探测超时（秒）
    LAN_SCAN_CONCURRENCY = 512  # 端口探测并发数
    SCAN_IDN_TIMEOUT_MS = 1500  # 扫描阶段 *IDN? 超时（毫秒）
    
    # 连接配置
    CONNECTION_TIMEOUT = 3000  # 连接超时时间（毫秒），设置为平衡响应速度和可靠性的中间值
    
    # 电阻调节步长（同时也是自动采集的最小步长）
    RESISTANCE_STEP = 100  # Ω

    # GUI配置
    WINDOW_TITLE = "太阳能板自动化测试工具"
    WINDOW_GEOMETRY = "1000x600"  # 窗口大小，减少纵向尺寸
    
    # 日志配置
    LOG_ENABLED = True
    LOG_LEVEL = "INFO"
