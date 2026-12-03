# 任务观察

先以 `python -m guardian.main monitor` 手动启动 Core。在单独终端预检取得 ID，再明确启用观察：

```powershell
.\.venv\Scripts\python.exe -m guardian.main task preflight --type BUILD_TEST --complexity HIGH --json
.\.venv\Scripts\python.exe -m guardian.main task observe-start --task-id <GUID>
.\.venv\Scripts\python.exe -m guardian.main task observe-status --task-id <GUID>
.\.venv\Scripts\python.exe -m guardian.main task observe-stop --task-id <GUID>
.\.venv\Scripts\python.exe -m guardian.main task outcome --task-id <GUID> --result COMPLETED
.\.venv\Scripts\python.exe -m guardian.main task accuracy --task-id <GUID>
```

monitor 尚未产生有效帧或未运行时返回 OBSERVER_NOT_RUNNING。观察默认关闭。后台线程每约五秒读取最新帧；SQLite 使用短锁等待，主采样循环只交付一个最新帧引用。单一 monitor 租约避免双写，崩溃后租约过期，退出关闭活动会话。每次最多八个观察，其中最多一个明确归属的观察。写入失败可能跳过样本，覆盖率会降低。

不带 PID 的观察标为 SYSTEM_LEVEL_ONLY。只有明确给出目标 `--pid` 时绑定创建时间，采样前后拒绝失效或重用的身份。权限缺失、变更的进程树或短命子进程可能使间隔 CPU 数据不足。进程树 RSS 会重复计共享页，因此这里使用 USS 私有驻留内存之和与首个有效样本差。显存与磁盘变化只供整机对照，排除于准确率之外。
