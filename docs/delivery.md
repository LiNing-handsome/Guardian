# Guardian V0.1 交付报告

项目位于 `D:\Guardian`。Core 支持硬件扫描、CPU/内存/提交内存/GPU/磁盘采样、CPU 和工作集排行、四级风险判断、Rich 实时面板、JSON 快照、连续 JSON 以及 SQLite 历史。Guardian 自身也有独立的进程观测字段。

## 技术栈

Python 3.11+、psutil、Windows CIM / GetPerformanceInfo / PDH、NVIDIA NVML 和 nvidia-smi、Rich、SQLite、JSON、pytest、Codex Agent Skills。实测 Python 3.13.7，依赖安装在项目的 `.venv`。

## 实际设备

| 项目 | 扫描结果 |
| --- | --- |
| 厂商、型号代码、系列 | LENOVO、83NN、Legion Y7000P IRX10 |
| CPU | Intel Core i7-14650HX，16 核 / 24 线程，AMD64 |
| 物理内存 | Windows 可见 34,070,192,128 字节（31.73 GiB） |
| GPU | NVIDIA GeForce RTX 5060 Laptop GPU |
| 显存与驱动 | 8,546,942,976 字节（8151 MiB），驱动 621.24 |
| Windows | Windows 11 家庭中文版，Build 26100 |
| BIOS 与电源 | S9CN13WW，采样时接入 AC |

[本机实测 JSON](../data/device-report.json)含采样时刻、全部资源和进程排行。CIM 报告设备代码与系列，可以用 `model_override` 添加商品显示名。

## 现场资源采样

2026-12-02 23:47:15（北京时间）的快照判断为 NORMAL。CPU 21.3%，物理内存使用率 38.9%，可用 19.38 GiB，Windows 提交内存 45.1%。NVML 记录 GPU 0%、已用显存 1.71 GiB、47 °C、功耗 9.02 W。物理磁盘活动率 4.3%，读取约 2.0 KiB/s，写入约 161.8 KiB/s。

## 验收

- pytest 31 项通过，覆盖硬件、内存阈值、CPU 持续时间和滞回、采样断点、GPU 失败降级、进程权限和退出竞争、SQLite 缓冲与保留、JSON 集成和只读系统调用。
- 本机 NVML 主路径读到了利用率、显存总量和用量、温度、功耗及功率上限。单独运行本机 nvidia-smi 回退也成功，回退模式下本机驱动的功率上限字段返回 N/A。
- 已在本机验证 `hardware`、`status`、`report`、`risk`、两种 `processes` 排序、实时面板和历史查询。一次限量运行写入 24 条采样。程序内模拟 Ctrl+C 触发 KeyboardInterrupt 后，另一次实机运行保存了全部 35 条缓冲样本并正常退出。
- 46.8 秒稳态测量中，Guardian 进程平均使用整机逻辑 CPU 容量的 0.16%（单逻辑处理器口径 3.84%），峰值工作集 63.8 MiB。该结果对应本机这一轮测量。
- 风险事件查询按指定时间窗口返回非 NORMAL 样本。
- 已验证项目内 Skill 的目录、frontmatter、字段参考和实际 PowerShell 调用。当前聊天在另一个项目下启动，项目级自动发现仍需从 `D:\Guardian` 打开的 Codex 会话验证。
- 普通用户可运行，原生进程句柄测试验证了有限查询权限和句柄释放。项目写入范围为自身文件和配置指定的 Guardian 历史库。

CPU 温度无可靠数据源，返回 N/A；共享或非 NVIDIA GPU 目前只提供 CIM 硬件信息。单次风险报告只能基于短采样窗口，持续压力需用实时模式观察。nvidia-smi 有超时保护，NVML 原生调用暂未做进程级隔离。

[V0.2 规划](development.md)包括设备覆盖、驱动读取隔离、长期性能基线、风险事件生命周期及任务资源需求估算。

## 项目结构

```text
Guardian/
├── .agents/skills/guardian/
│   ├── SKILL.md
│   └── references/resource-fields.md
├── guardian/
│   ├── __init__.py
│   ├── main.py
│   ├── config.py
│   ├── adapters/
│   │   ├── disk_activity.py
│   │   ├── nvidia_adapter.py
│   │   └── windows_adapter.py
│   ├── core/
│   │   ├── hardware_detector.py
│   │   ├── history_manager.py
│   │   ├── process_analyzer.py
│   │   ├── resource_monitor.py
│   │   └── risk_analyzer.py
│   ├── defaults/
│   │   ├── default.json
│   │   ├── hardware_profile.json
│   │   └── thresholds.json
│   ├── interfaces/
│   │   ├── cli.py
│   │   └── json_output.py
│   ├── models/
│   │   ├── hardware.py
│   │   ├── process.py
│   │   ├── resource.py
│   │   └── risk.py
│   └── utils/
│       ├── logger.py
│       └── platform_check.py
├── config/
│   ├── default.json
│   ├── hardware_profile.json
│   └── thresholds.json
├── data/
│   └── .gitkeep
├── logs/
│   └── .gitkeep
├── tests/
│   ├── conftest.py
│   ├── test_config.py
│   ├── test_hardware.py
│   ├── test_history.py
│   ├── test_json.py
│   ├── test_monitor.py
│   ├── test_process.py
│   ├── test_risk.py
│   └── test_safety.py
├── docs/
│   ├── architecture.md
│   ├── delivery.md
│   ├── development.md
│   └── hardware_compatibility.md
├── .gitignore
├── README.md
├── pyproject.toml
└── requirements.txt
```

本地运行还生成了 `.venv`、`data/device-report.json`、`data/guardian.sqlite3` 和 `logs` 下的实测输出。
