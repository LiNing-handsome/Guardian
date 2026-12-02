# 开发和测试

项目依赖 Python 3.11+、psutil、nvidia-ml-py、Rich、SQLite 和 pytest。Windows 调用边界在 `guardian/adapters`。本地源码可直接用 `python -m guardian.main` 运行，安装 Python 包后可使用 `guardian`。根目录的 `config` 是仓库运行配置；修改发布默认值时同步更新 `guardian/defaults` 中的内置配置。

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m guardian.main monitor --samples 5
.\.venv\Scripts\python.exe -m guardian.main history --minutes 15
```

新增平台读取能力时，用正常值、不可用值和权限错误验证降级。监控仅需普通用户环境。持续运行性能测试以达到稳定采样后的 CPU 时间和峰值 RSS 为参考，同时记录设备和运行时长。

## V0.2 技术规划

1. 增加跨设备兼容性回归，包括混合显卡、多磁盘和 NVML 字段支持不全的组合。
2. 建立更长的开销基线，分别测量进程枚举、CIM 首次扫描和 NVIDIA 回退的耗时，并评估隔离原生驱动调用。
3. 为持续高占用事件记录开始、结束、峰值、持续时间和数据置信度。
4. 为构建、媒体和本地模型任务增加只读需求估算，验证分批执行与并发建议的准确性。
