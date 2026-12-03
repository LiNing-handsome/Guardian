# CPU 温度适配

只查询已运行的 LibreHardwareMonitor WMI 提供者，不下载安装、启动或提权。仅接受明确 CPU 标识路径、对应 SensorType、已知名称及有效单位/范围。Package、各 Core 和最高 Core 单独输出；Package Power 仅来自明确的对应传感器。CPU、主板和 GPU 温度保持独立。

Guardian 标记采集时间、名称、类型、来源、单位。超过 15 秒未刷新时将此前有效的读数标记 STALE 并清除数值。没有观测时为 UNAVAILABLE。CIM 查询独立线程运行、有界超时。时间是本程序获取时间，LHM WMI 没有提供原始硬件读取时刻。

当前机器的 LHM 和 OHM 命名空间不可用。现有 CPU 温度/功耗为 UNAVAILABLE；可选桥接和数据拒绝规则有模拟证据。
