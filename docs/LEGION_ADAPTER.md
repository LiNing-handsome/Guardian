# Lenovo Legion 适配

设备识别联合 Windows CIM 的厂商、系列、系统 SKU、系统产品名和型号。目标为 83NN / Legion Y7000P IRX10。S9CN13WW 标记 DISCOVERED，表示已完成本机发现和权限探测。其他 BIOS 为 UNVERIFIED。主板、BIOS 日期、Windows Build 可由 hardware --detail 查看。

Windows GetSystemPowerStatus 提供 AC、电池、充电状态和百分比。root/wmi BatteryStatus 只有一块活动电池且读数新鲜时附其剩余容量。容量采用该设备电池报告的 mWh；百分比为 Windows 指示值。AC 状态和充电状态发生可见变化时在报告里产生 event，monitor 通过原有 SQLite 后台写入。适配器额定瓦数为 null。

能力状态来自数据读取和已验证的接口可见性。Lenovo GameZone 类与方法已探测，当前账户实例查询拒绝访问。未调用厂商方法或升级权限。硬件健康综合电源、模式、温度、风扇、限频和可用性，独立于资源风险。缺少 CPU 温度时，健康检查不会给 CPU 温度标注正常。CPU 温度告警点 90/100°C 属于监控提示；GPU 优先采用自身慢速阈值和明确的热限制标志。
