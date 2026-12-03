# 任务画像

`task profile` 输出未入库的 UUID 画像。只有 `predict` 和 `preflight` 保存对应画像及预测并返回可观察的任务 ID。类型包含 CODE_ANALYSIS、BUILD_TEST、LOCAL_AI_INFERENCE、DATA_PROCESSING、BROWSER_AUTOMATION、FILE_PROCESSING 和 UNKNOWN。

支持简易参数及 `--input-json`，仅接受结构化枚举和有界数值。工作量的可选字段为 files、tests、model_parameters_b、quantization、data_gib、estimated_duration_minutes。可用 workload_size 和 concurrency 指出规模及并发。具体分类或复杂度不明时返回 UNKNOWN；输入计数足够时可按公开规则推断复杂度。来源为 USER_PROVIDED、SKILL_INFERRED、HISTORICAL_PROFILE 或 HEURISTIC。简短 description 只在当前进程用于关键词推断；不采集项目内容。

推理默认检查 GPU；明确 CPU 推理可用 `--cpu-only`，其他类型可用 `--gpu`。紧急程度、优先级、可中断性只用于建议。
