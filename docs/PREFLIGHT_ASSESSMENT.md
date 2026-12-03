# 执行前评估

Preflight 使用当前设备快照。比较 P50/P90、系统余量及安全预留：默认 RAM 3 GiB、VRAM 0.5 GiB、目标盘 5 GiB、CPU 10 个百分点。覆盖目标盘可用 `--drive D:`，GPU 使用明确索引（默认 0）。挂载目标或标准化可比较的 GPU 信息缺失时将对应维度列入 unavailable。默认 15 秒快照有效期；既有风险阈值沿用 V0.2.1。

余量低于中心预算或已有严重风险给出 DEFER；接近上界、现有高占用或不确定性给出 CAUTION；缺关键证据为 UNKNOWN；关键输入充分、区间覆盖且置信度合适才给 READY。已证实的压力可以在 assessment_status=INSUFFICIENT 时给出 DEFER。风险、判断覆盖范围和预测置信度分开。

优先级、紧急程度和不可中断性只改变建议。占用列表是 CPU/RAM 的现有观测，无依据的 GPU 进程归属会标 unavailable。建议不触发自动关闭、暂停或硬件切换。
