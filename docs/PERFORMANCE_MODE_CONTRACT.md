# 性能模式契约

模式枚举 QUIET、BALANCED、PERFORMANCE、CUSTOM、UNKNOWN。每个结果含 source、confidence、timestamp、data_quality。

本机 S9CN13WW 的 GameZone 类元数据可见，实例查询拒绝访问，自动读取返回 UNKNOWN。其他 BIOS 没有可校验的模式映射。Windows 电源计划、功耗和频率无需参与模式解释。

用户确知当前模式时，可以在子命令前指定 `--confirmed-mode QUIET|BALANCED|PERFORMANCE|CUSTOM`。报告标为 MANUAL_CONFIRMED / USER_REPORTED，仅适用于当前调用或会话。命令不会切换模式，也不会跟踪会话中的手动切换。
