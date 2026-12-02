# GPU 显存契约 · schema_version 2

标准用途是回答“GPU 目前还有多少显存可分配”。定义 `used_bytes = total_bytes - free_bytes`，包括已分配与系统保留部分。风险引擎使用 `100 × used_bytes / total_bytes`。驱动保留量单列，计算使用率时无需再加减。此值不能用于推算某个程序实际分配的显存。

| memory 字段 | 单位和来源 |
| --- | --- |
| total_bytes / raw_total_bytes | 接口返回的总 FB 显存，字节 |
| free_bytes / raw_free_bytes | 接口返回的当前空闲 FB 显存，字节 |
| used_bytes | 可验证的总量与空闲量之差；缺失或无效时为 null |
| raw_used_bytes | 对应后端返回的原始 used，保留其原始统计口径 |
| reserved_bytes | NVML v2 的 reserved 或 smi 的 memory.reserved，旧接口和 N/A 为 null |
| accounting_mode | 有效总量大于零且空闲量在 [0,total] 时为 TOTAL_MINUS_FREE，否则为 UNKNOWN |
| comparable | 上述标准占用率可用时为 true，仅对同设备同一显存范围有意义 |

`resources.gpu.devices[]` 的旧 gpu_memory_*_bytes 字段继续提供，used 别名使用标准值。每行注明 backend、backend_version（无法读取时 null）、gpu_driver_version、UTC timestamp 和 data_quality。GPU 组提供实际后端；smi 主路径成功时附绝对 executable。采样原始单位为 NVML 字节或 smi MiB，smi 转换为字节后仍只有 MiB 精度。不同快照的负载变化和舍入可能影响恰在阈值上的首次判定。

NVML v1 的 used 包含保留部分；v2 单独提供 reserved。不同版本文档及驱动对 used 的表述和表现存在差异。Guardian 保留该值供诊断，标准计算只用同次调用的 total 和 free。v2 不支持时读取 v1。smi 优先查询 memory.reserved，旧工具拒绝该查询时重试原字段集。任一后端返回无效 total/free 时，风险引擎排除该占用率。接口完全失效时整组 unavailable。固定保留量未进入代码或阈值。[NVML v1](https://docs.nvidia.com/deploy/nvml-api/620/api/structnvmlMemory__t.html) · [NVML v2](https://docs.nvidia.com/deploy/nvml-api/api/structnvmlMemory__v2__t.html) · [NVIDIA System Management Interface](https://docs.nvidia.com/deploy/nvidia-smi/)

历史 JSON 新增 schema_version=2。查询没有版本标记的旧行时返回 schema_version=1、accounting_mode=LEGACY_UNKNOWN，旧数值原样返回。禁止把旧行与新行拼成同口径显存趋势。SQL 表结构保持兼容，无内容迁移；history 查询以只读连接执行。回退应用代码后仍可读取原有列，旧客户端应按版本分段展示新旧记录。
