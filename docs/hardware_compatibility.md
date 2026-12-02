# Windows 硬件兼容性

| 指标 | 来源 | 降级 |
| --- | --- | --- |
| CPU 型号、厂商、型号、系列、BIOS | Windows CIM | 缺失字段返回 null |
| 核心数、逻辑处理器、内存、启动时间 | psutil | 指标独立降级 |
| AC 电源 | GetSystemPowerStatus | 电源状态未知时返回 null |
| Windows 提交内存 | GetPerformanceInfo | 返回 null，仍报告物理内存 |
| GPU 名称和驱动 | NVML / nvidia-smi、CIM | CIM 仅用于硬件信息 |
| GPU 遥测 | NVML / nvidia-smi | 保留 CPU、内存、磁盘、进程读数 |
| 磁盘容量与传输速率 | psutil | 保留能读取的卷和指标 |
| 物理磁盘活动 | PDH 英文 Idle Time 计数器 | 计数器不可用时返回 null |
| CPU 温度 | V0.1 无可靠数据源 | 返回 null 并给出原因 |

参考机器的真实硬件与采样值见[交付报告](delivery.md)。CIM 显示 `LENOVO`、`83NN` 和 `Legion Y7000P IRX10`。商品名可用 `model_override` 补充。显存使用 NVML 或 nvidia-smi 的容量读数。

V0.1.1 已在 Legion Y7000P IRX10、RTX 5060 Laptop、621.24 驱动复测 NVML v2 与 smi。旧驱动兼容路径经测试夹具验证，具体限制见 [GPU 显存契约](GPU_MEMORY_CONTRACT.md)。
