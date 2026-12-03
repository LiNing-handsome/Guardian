# 风扇转速契约

RPM 只来自已存在的 LibreHardwareMonitor Fan 类型传感器。每条记录含可读名称、标识、单位、来源、时间及 RPM。没有可验证物理映射时保留原名。detected_count 反映可读条目数，不代表物理风扇总数。过期读数标记 STALE 且不提供实时 RPM。

本机 Win32_Fan 有一个通用设备记录但无速率值，不能提供 RPM。GameZone/风扇表元数据不足以证明实际 RPM。单/双风扇、缺失和过期由模拟测试验证。
