# 任务资源记忆

与 Core 共用 Guardian 自身 SQLite 库，新增 task_meta（schema_version=1）、task_profiles、task_sessions、task_observations、task_monitor。旧 samples 表和记录保留原语义。方案为增量建表，无旧记录重写；老版本仍能读原 Core 表。未知任务 schema 版本拒绝写入。

预测、结果、租约和采样使用独立事务。读取用只读连接；SQLite 写锁有短超时，观察跳过受阻帧，下次尝试继续。一个观察只保留最多 1440 个样本；归档查询最多 100 个会话，默认保留期 30 天。删除由 Guardian 在维护自己的库时按策略处理任务记录。不存在云端同步。

只有已完成、正常停止且前后设备环境匹配的会话，满足采样时长、覆盖率和明确进程身份，才可为 CPU 与私有工作集预测提供历史样本。任务类型 UNKNOWN、失败、取消、观察中断、整机级、上下文变化和明显缺失排除。若用户发现任务分类错误，可将结果标为 INSUFFICIENT。准确度命令在默认少于 10 个有效预测回放时只提供样本对照与 INSUFFICIENT，聚合覆盖率留空。
