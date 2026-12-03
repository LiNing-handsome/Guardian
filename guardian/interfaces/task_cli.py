import json
from pathlib import Path

from guardian.core.prediction_accuracy import detail, matching_history
from guardian.core.preflight_assessor import assess
from guardian.core.resource_predictor import predict
from guardian.core.task_observer import process_identity
from guardian.core.task_profiler import ENUMS, NUMBERS, profile_task
from guardian.core.task_resource_memory import RESULTS
from guardian.interfaces.json_output import emit, envelope


EVALUATIONS = ("profile", "predict", "preflight")


def register(commands):
    task = commands.add_parser("task", help="Profile tasks, estimate resources and manage explicit observation")
    actions = task.add_subparsers(dest="task_action", required=True)
    for action in (*EVALUATIONS, "observe-start", "observe-stop", "observe-status", "history", "outcome", "accuracy"):
        p = actions.add_parser(action, help=action.replace("-", " "))
        p.add_argument("--json", action="store_true", help="Output the JSON report")
        if action in EVALUATIONS:
            p.add_argument("--input-json", help="Optional task metadata as a JSON object; unknown keys are discarded")
            for key, choices in ENUMS.items():
                p.add_argument("--type" if key == "task_type" else "--" + key.replace("_", "-"), dest=key, choices=choices)
            for key, (_, _, integer) in NUMBERS.items():
                p.add_argument("--" + key.replace("_", "-"), type=int if integer else float)
            p.add_argument("--description", help="Optional short classification hint; never stored")
            acceleration = p.add_mutually_exclusive_group()
            acceleration.add_argument("--gpu", action="store_true", default=None, help="Require GPU capacity")
            acceleration.add_argument("--cpu-only", dest="gpu", action="store_false", default=None)
        if action in ("observe-start", "observe-stop", "outcome", "observe-status", "history", "accuracy"):
            p.add_argument("--task-id", required=action in ("observe-start", "observe-stop", "outcome"))
        if action in ("predict", "preflight", "observe-start"):
            p.add_argument("--drive", help="Target Windows drive letter (defaults to current volume)")
        if action in ("predict", "preflight"):
            p.add_argument("--gpu-index", type=int, default=0, help="Target GPU index as listed by Guardian")
        if action == "observe-start":
            p.add_argument("--pid", type=int, help="Explicit existing root PID; identity is captured before observation")
        if action == "outcome":
            p.add_argument("--result", required=True, choices=RESULTS)


def volume(raw):
    import re
    drive = (raw or Path.cwd().drive).rstrip("/\\").casefold()
    if drive and not re.fullmatch(r"[a-z]:", drive):
        raise ValueError("Target drive must be a Windows drive letter")
    return drive or None


def arguments(args):
    if args.input_json:
        if len(args.input_json) > 8192:
            raise ValueError("Task metadata is too large")
        try:
            fields = json.loads(args.input_json)
        except ValueError:
            raise ValueError("Invalid task input JSON") from None
    else:
        fields = {}
    if not isinstance(fields, dict):
        raise ValueError("Task input must be a JSON object")
    for name in (*ENUMS, *NUMBERS, "description", "gpu"):
        value = getattr(args, name)
        if value is not None:
            fields[name] = value
    return profile_task(fields)


def execute(args, memory, policy, report=None):
    mode = args.task_action
    if mode in EVALUATIONS:
        profile = arguments(args)
        if mode == "profile":
            emit(envelope(task_profile=profile))
            return
        if args.gpu_index < 0:
            raise ValueError("GPU index must be nonnegative")
        initial = predict(profile, report, {}, policy)
        initial["context"]["gpu_index"] = args.gpu_index
        history = matching_history(memory, profile, initial["context"])
        prediction = predict(profile, report, history, policy)
        prediction["context"].update(gpu_index=args.gpu_index, target_volume=volume(args.drive))
        assessment = assess(profile, prediction, report, policy, drive=volume(args.drive),
                            gpu_index=args.gpu_index, active_tasks=memory.active_count())
        memory.save(profile, prediction)
        report.update(task_profile=profile, resource_prediction=prediction)
        if mode == "preflight":
            report["preflight"] = assessment
        emit(report)
        return

    identity = args.task_id
    if mode == "observe-start":
        if args.pid is not None and args.pid <= 0:
            raise ValueError("PID must be positive")
        if not memory.monitor_running():
            emit(envelope(task={"task_id": identity, "status": "OBSERVER_NOT_RUNNING"}))
            return
        saved = memory.sessions(identity)
        expected_drive = saved[0]["prediction"]["context"].get("target_volume") if saved else None
        drive = volume(args.drive) if args.drive else expected_drive or volume(None)
        state = memory.start(identity, args.pid, process_identity(args.pid) if args.pid else None, drive)
        payload = {"task_id": identity, "status": state}
    elif mode == "observe-stop":
        state = memory.stop(identity)
        rows = memory.sessions(identity)
        payload = {"task_id": identity, "status": state}
        if rows:
            payload["observed"] = detail(rows[0], memory.samples(identity))
    elif mode == "outcome":
        payload = {"task_id": identity, "status": memory.outcome(identity, args.result)}
        rows = memory.sessions(identity)
        if rows:
            payload["observed"] = detail(rows[0], memory.samples(identity))
    elif mode == "accuracy":
        rows = memory.sessions(identity)
        details = [(row["id"], detail(row, memory.samples(row["id"]))) for row in rows]
        aggregates = {}
        for _, evaluation in details:
            for key, value in evaluation["comparison"].items():
                if value is not None:
                    aggregates.setdefault(key, []).append(value["covered"])
        metrics = {key: {"sample_count": len(values),
                         "observed_coverage": sum(values)/len(values) if len(values) >= policy["history_min"] else None,
                         "status": "OBSERVED" if len(values) >= policy["history_min"] else "INSUFFICIENT"}
                   for key, values in aggregates.items()}
        payload = {"status": "OBSERVED" if any(m["status"] == "OBSERVED" for m in metrics.values()) else "INSUFFICIENT",
                   "metrics": metrics, "sessions": [{"task_id": key, **value} for key, value in details]}
    else:
        rows = memory.sessions(identity)
        payload = {"status": "ACTIVE" if any(row["state"] == "ACTIVE" for row in rows) else "NO_ACTIVE_OBSERVATION",
                   "monitor_running": memory.monitor_running(), "sessions": rows}
    emit(envelope(task=payload))
