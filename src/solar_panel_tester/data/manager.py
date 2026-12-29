import csv
from datetime import datetime


def should_record_auto_point(
    voltage: float,
    last_recorded_voltage: float | None,
    delta_v: float = 0.10,
    *,
    is_last: bool = False,
) -> bool:
    """判断全自动采集当前点是否需要记录。

    规则：
    1. 首个点（`last_recorded_voltage is None`）必记；
    2. 最后一个点（如 `100 Ω`，`is_last=True`）必记；
    3. 其余点当电压相对「上一次已记录电压」降低 >= `delta_v` 时记录。
    """
    if last_recorded_voltage is None:
        return True
    if is_last:
        return True
    return (last_recorded_voltage - voltage) >= delta_v


def is_ocv_stabilized(
    samples: list[float],
    consecutive: int = 3,
    tolerance_v: float = 0.002,
) -> bool:
    """判断最近的 `consecutive` 次开路电压读数是否已稳定在 `tolerance_v` 范围内。"""
    if len(samples) < consecutive:
        return False
    window = samples[-consecutive:]
    return (max(window) - min(window)) <= tolerance_v


class DataManager:
    def __init__(self):
        # 数据存储
        self.data = []
        self.column_count = 0
    
    def record_data(self, resistance, voltage, current=None):
        """记录数据"""
        try:
            # 更新列计数
            self.column_count += 1
            
            # 保存到数据列表
            if len(self.data) < 3:
                self.data.append([])  # IT8811数据
                self.data.append([])  # DMM6500数据
                self.data.append([])  # KEYSIGHT 34461A数据
            
            self.data[0].append(resistance)
            self.data[1].append(voltage)
            self.data[2].append(current if current else "")
            
            return True, self.column_count
        except Exception as e:
            return False, f"记录数据失败: {str(e)}"
    
    def save_to_csv(self):
        """保存数据到CSV文件"""
        if not self.data:
            return False, "没有数据可保存", ""
        
        try:
            # 生成带日期时间的文件名
            filename = f"test_data_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
            

            
            # 写入新的 CSV 文件（UTF-8 BOM 避免 Windows Excel 中文乱码）
            with open(filename, 'w', newline='', encoding='utf-8-sig') as csvfile:
                writer = csv.writer(csvfile)
                
                # 写入标题
                headers = ['设备']
                for i in range(1, self.column_count + 1):
                    headers.append(f'触发{i}')
                writer.writerow(headers)
                
                # 写入IT8811数据
                row1 = ['IT8811 (电阻)'] + self.data[0]
                writer.writerow(row1)
                
                # 写入DMM6500数据
                row2 = ['DMM6500 (电压)'] + self.data[1]
                writer.writerow(row2)
                
                # 写入KEYSIGHT 34461A数据
                row3 = ['KEYSIGHT 34461A (电流)'] + (self.data[2] if len(self.data) > 2 else [])
                writer.writerow(row3)
            
            return True, f"数据已保存到 {filename}", filename
        except Exception as e:
            return False, f"保存数据失败: {str(e)}", ""
    
    def clear_data(self):
        """清空数据"""
        self.data = []
        self.column_count = 0
        return True, "数据已清空"
