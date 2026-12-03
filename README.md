# Guardian V0.3.0

Guardian Core 是独立运行的 Windows 资源监控工具。它使用 Windows CIM、GetPerformanceInfo、PDH、psutil 和 NVIDIA NVML 读取设备与资源数据，由 Rich 展示，并通过 SQLite 保留本地历史。Guardian Skill 使用同一个 CLI 向 Codex 提供资源评估。

## 安装

以普通用户身份在 PowerShell 中运行。需要 Windows 11 和 Python 3.11 或更高版本。NVIDIA 遥测使用现有驱动。

```powershell
Set-Location D:\Guardian
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m guardian.main version
```

本机交付时已建好虚拟环境。从其他目录运行时，可先切换到项目根目录。需要显式指定配置目录时，将 `--config-dir` 放在子命令之前。

## 使用

PowerShell 中先执行 `$guardian = ".\.venv\Scripts\python.exe"`。

| 用途 | 命令 |
| --- | --- |
| 查看设备 | `& $guardian -m guardian.main hardware` |
| 生成快照 | `& $guardian -m guardian.main status --json` |
| 持续监控 | `& $guardian -m guardian.main monitor` |
| 内存排行 | `& $guardian -m guardian.main processes --sort memory --limit 10` |
| CPU 排行 | `& $guardian -m guardian.main processes --sort cpu --limit 10` |
| 风险分析 | `& $guardian -m guardian.main risk --json` |
| 完整机器可读报告 | `& $guardian -m guardian.main report --json` |
| 最近一小时风险记录 | `& $guardian -m guardian.main history --minutes 60 --events` |
| 运行测试 | `& $guardian -m pytest -q` |

实时模式可以按 Ctrl+C 退出，也可以用 `--samples 10` 自动结束。使用 `monitor --json` 可持续获取 JSON 对象。实时模式将采样写入 SQLite。独立快照仅读取实时状态。

从 `D:\Guardian` 打开的 Codex 项目可使用 [Guardian Skill](.agents/skills/guardian/SKILL.md)。例如“用 $guardian 检查当前机器能否开始大型编译”。设备扫描和首轮 CPU、进程采样需要数秒。

## V0.1.1 运行说明

详见 [变更清单](docs/V0.1.1_CHANGELOG.md)、[验证结果](docs/V0.1.1_VALIDATION.md)、[显存口径](docs/GPU_MEMORY_CONTRACT.md)及[评估状态](docs/DATA_QUALITY_MODEL.md)。

旧配置自动补齐新增默认项。可在 default.json 的 history 对象内设置 capacity、max_retries、retry_seconds、recovery_seconds；默认分别为 256、4、0.5 秒和 60 秒。新增 gpu_worker 对象可设置 path（显式信任的 nvidia-smi.exe 绝对路径）、timeout（5 秒）、cooldown（5 秒）及 max_restarts（3 次）。默认查找系统目录和 NVIDIA 官方 NVSMI 目录。仅配置可信程序，系统 PATH 不参与搜索。

## 配置与数据

- `config/default.json` 配置进程排行榜长度、历史位置、批量写入间隔和保留期限。默认数据目录是 `data`，采样保留 7 天。
- `config/thresholds.json` 配置采样周期、风险阈值、持续时间和滞回。内存余量配置中的 GB 按 GiB 计算。
- `config/hardware_profile.json` 可以用 `model_override` 添加自定义显示名。真实扫描字段原样保留。
- 数据缺失在终端显示为 N/A，在 JSON 中显示为 `null`。用 `data_quality` 检查数据覆盖情况。瞬时快照只覆盖采样期间能确认的风险。观察 CPU、提交内存和磁盘的持续风险请运行实时监控。
- Guardian 只读取硬件及资源状态。历史只保存资源采样和风险等级。进程排行包含名称、PID、CPU、RSS、状态、创建时间，无完整命令行或凭据。

另见 [架构](docs/architecture.md)、[开发与 V0.2 规划](docs/development.md)、[硬件兼容性](docs/hardware_compatibility.md)和[交付报告](docs/delivery.md)。

## V0.2 Lenovo Legion 硬件感知

在项目根目录使用项目 Python 执行 `-m guardian.main hardware --detail`；可用 `thermal --json`、`power --json`、`performance-mode --json`、`throttling --json`、`hardware-health --json` 查询各维度。原 `report --json` 增加 `hardware_intelligence`，`monitor` 记录会话基线。 `--confirmed-mode` 放在子命令之前。

[硬件发现](docs/V0.2_HARDWARE_DISCOVERY.md) · [验证报告](docs/V0.2_VALIDATION.md) · [适配说明](docs/LEGION_ADAPTER.md) · [温度契约](docs/THERMAL_SENSOR_CONTRACT.md) · [模式契约](docs/PERFORMANCE_MODE_CONTRACT.md) · [基线方案](docs/PERFORMANCE_BASELINE.md)

## V0.2.1 深度硬件诊断

使用项目 Python 运行 `-m guardian.main legion-diagnostics --json`。监控可通过全局 `--task-type compile|inference|gaming|general` 记录人工任务分类。模式和传感器信息受系统可读接口限制。详见 [验证](docs/V0.2.1_VALIDATION.md)、[变更](docs/V0.2.1_CHANGELOG.md)、[硬件研究](docs/V0.2.1_HARDWARE_RESEARCH.md)。

## V0.3 Agent 资源评估

```powershell
.\.venv\Scripts\python.exe -m guardian.main task preflight --type BUILD_TEST --complexity HIGH --json
.\.venv\Scripts\python.exe -m guardian.main task --help
```

报告含预测区间、余量、置信度及缺失指标。明确启用 task observe-start 才记录任务，详情见 [任务观察](docs/TASK_OBSERVATION.md)、[评估规则](docs/PREFLIGHT_ASSESSMENT.md)和[验证](docs/V0.3_VALIDATION.md)。
