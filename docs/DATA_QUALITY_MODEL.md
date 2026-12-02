# 资源风险与判断范围

风险对象保留 level、reasons、unavailable、timestamp，并增加 assessment_status 和 confidence_notes。

| 状态 | 判定及消费方式 |
| --- | --- |
| HEALTHY | 当前规则输入均有有效观测，可按风险等级评估任务。持续风险仍需积累时间窗口。 |
| DEGRADED | CPU 或可用物理内存仍有观测，部分指标缺失。列明缺失字段；对 GPU 任务单独检查目标 GPU 的 comparable 和 data_quality。 |
| INSUFFICIENT | CPU 和可用物理内存同时不可读，或命令未执行资源评估。没有已触发压力时 level=UNKNOWN。若其他有效指标已触发告警，保留该告警，同时报告证据不足。 |

所有关键指标缺失时，reasons 为空，unavailable 列出实际缺失项。缺失指标清除其压力窗口；其他已观测指标上的压力不被掩盖。多设备的部分字段缺失会标为 [partial]。硬件、版本和历史查询返回的风险占位标记 resource_assessment，不能用于任务放行。

实时报告的 history_status 描述持久化：ACTIVE、RETRYING、COOLDOWN 或 UNAVAILABLE；pending 表示尚未确认提交的样本数，dropped 表示队列满而被拒绝的累计新增样本。ACTIVE 仍可能有 pending。历史写入状态独立于机器压力。退出日志报告未保存及丢弃数量。

GPU 进程失效后 CPU、RAM、磁盘继续更新；记下 unavailable_reason。UNKNOWN 或 INSUFFICIENT 时重新取样，仍不足时告知用户检查系统状态。
