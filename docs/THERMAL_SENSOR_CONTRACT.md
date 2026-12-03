# 温度与散热契约

数值单位为 Celsius、RPM、W 与 MHz。缺失值为 null，且附状态。GPU 的传感器名、采集时间与来源沿用独立采集子进程的观测，NVML 额外读取慢速阈值、图形和显存时钟及 Clock Event Reasons。其他后端能读取哪些指标取决于驱动。来源不支持的字段保持空值。

CPU 和风扇可选读取现有 LibreHardwareMonitor 的 root/LibreHardwareMonitor Sensor 命名空间。Core 不启动或安装提供者，轮询约五秒一次，独立线程中执行限时只读 CIM。只认已知 CPU 硬件路径、正确的 SensorType 及 Package/Core 命名规则。主板类读数另存。WMI 暴露的温度、风扇、功耗采用提供者约定单位；显式非标准单位、数值越界及超过 15 秒的 Guardian 采集结果拒收。时间戳是本程序查询时刻；提供者不暴露内部传感器更新时间。没有采用 ACPI 热区作为 CPU 温度。

NVML 软件/硬件热慢速对应 THERMAL_THROTTLING，软件功耗帽为 POWER_LIMIT，硬件 Power Brake、Board Limit、Reliability 等记为 PLATFORM_LIMIT，带原始掩码。未知位保持 UNKNOWN。明确读到没有受关注限制才输出 NONE_DETECTED，普通低频本身无诊断意义。本机 CPU 频率参考值来自 Windows/psutil，未验证基础频率、CPU 热限制/功耗/电流标志。相关结果不作推断。[NVIDIA 事件语义](https://docs.nvidia.com/deploy/nvidia-smi/#clocks-event-reasons)
