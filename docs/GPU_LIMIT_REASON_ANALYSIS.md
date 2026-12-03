# RTX 5060 Laptop GPU 时钟限制

本机驱动 621.24，NVML 13.621.24。CurrentClocksEventReasons 在复查中返回 1024（0x400）；同机 nvidia-smi PERFORMANCE 的 Reliability 显示 Active。项目依赖中的 pynvml 将该位命名为 nvmlClocksThrottleReasonReliability，与 NVIDIA R620 官方事件名称和本机工具一致。

Reliability Policy 正在限制 GPU 时钟上限，属于驱动可靠性约束。由此可报告 active_clock_constraint=true。此位未提供工作负载、所请求时钟、无约束时钟或吞吐量对照，因此 measured_performance_loss=null。低负载、低频或温度单值也不能量化实际性能损失。

Guardian 保留 PLATFORM_LIMIT 作为兼容分类，增加 RELIABILITY_POLICY 原因代码。0x20/0x40 分别表示软件/硬件热慢速，0x04 表示软件功耗帽，0x80 是硬件 Power Brake，0x200 是板级运行约束，0x400 是可靠性策略。未知位保留原始掩码；泛化 Hardware Slowdown 位本身无法区分热与外部制动。NONE_DETECTED 仅描述该样本。

[NVML R620](https://docs.nvidia.com/deploy/nvml-api/620/api/group__nvmlClocksEventReasons.html) · [nvidia-smi 事件语义](https://docs.nvidia.com/deploy/nvidia-smi/#clocks-event-reasons)
