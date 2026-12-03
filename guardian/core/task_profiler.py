from math import isfinite
from uuid import uuid4

from guardian.core.hardware_detector import iso_time
from guardian.models.task_profile import COMPLEXITIES, SOURCES, TASK_TYPES, TaskProfile

ENUMS = {
    "task_type": TASK_TYPES, "complexity": COMPLEXITIES, "workload_size": ("SMALL", "MEDIUM", "LARGE", "UNKNOWN"),
    "priority": ("CRITICAL", "HIGH", "NORMAL", "LOW"), "urgency": ("IMMEDIATE", "URGENT", "NORMAL", "FLEXIBLE"),
    "interruptibility": ("INTERRUPTIBLE", "NON_INTERRUPTIBLE", "UNKNOWN"), "profile_source": SOURCES,
    "quantization": ("FP32", "FP16", "BF16", "INT8", "INT4", "UNKNOWN"),
}
DEFAULTS = dict(task_type="UNKNOWN", complexity="UNKNOWN", workload_size="UNKNOWN",
                priority="NORMAL", urgency="NORMAL", interruptibility="UNKNOWN")
NUMBERS = {"files": (1, 10**9, True), "tests": (1, 10**8, True), "model_parameters_b": (.01, 2000, False),
           "data_gib": (.000001, 10**7, False), "estimated_duration_minutes": (.01, 100000, False),
           "concurrency": (1, 128, True)}
PATTERNS = (
    ("LOCAL_AI_INFERENCE", ("ollama", "inference", "推理", "量化模型")),
    ("BUILD_TEST", ("maven", "gradle", "compile", "build", "pytest", "编译", "构建", "测试套件")),
    ("BROWSER_AUTOMATION", ("playwright", "selenium", "browser automation", "浏览器自动化")),
    ("CODE_ANALYSIS", ("repository", "codebase", "代码仓库", "代码分析", "审查代码")),
    ("DATA_PROCESSING", ("parquet", "data processing", "etl", "数据处理", "数据分析")),
    ("FILE_PROCESSING", ("batch files", "file processing", "批量文件", "批量转换")),
)


def profile_task(fields: dict) -> TaskProfile:
    if not isinstance(fields, dict):
        raise ValueError("Task input must be a JSON object")
    text = fields.get("description", "")
    if not isinstance(text, str) or len(text) > 4096:
        raise ValueError("Description must be text of up to 4096 characters")
    text = text.casefold()
    inferred_type = next((kind for kind, words in PATTERNS if any(word in text for word in words)), "UNKNOWN")
    workload = {}
    for key, (minimum, maximum, integer) in NUMBERS.items():
        value = fields.get(key, 1 if key == "concurrency" else None)
        if value is not None and (type(value) not in (int, float) or (integer and type(value) is not int)
                                  or not isfinite(value) or not minimum <= value <= maximum):
            raise ValueError(f"Invalid task field: {key}")
        workload[key] = value
    parsed = {}
    for key, choices in ENUMS.items():
        default = inferred_type if key == "task_type" else DEFAULTS.get(key, "UNKNOWN")
        if key == "profile_source":
            default = "HEURISTIC" if text and "task_type" not in fields else "USER_PROVIDED"
        value = fields.get(key, default)
        if value not in choices:
            raise ValueError(f"Invalid task field: {key}")
        parsed[key] = value
    if parsed["complexity"] == "UNKNOWN":
        n = max(workload["files"] or 0, workload["tests"] or 0)
        if n or workload["data_gib"] or workload["model_parameters_b"]:
            scale = max(n / 1000, workload["data_gib"] or 0, (workload["model_parameters_b"] or 0) / 7)
            parsed["complexity"] = "VERY_HIGH" if scale >= 30 else "HIGH" if scale >= 3 else "MEDIUM" if scale >= 1 else "LOW"
            if "profile_source" not in fields:
                parsed["profile_source"] = "HEURISTIC"
    gpu = fields.get("gpu", parsed["task_type"] == "LOCAL_AI_INFERENCE")
    if type(gpu) is not bool:
        raise ValueError("gpu must be boolean")
    return TaskProfile(task_id=str(uuid4()), created_at=iso_time(),
                       hardware_requirements={"cpu": True, "ram": True, "disk": True, "gpu": gpu, "vram": gpu},
                       workload={key: workload[key] for key in ("files", "tests", "model_parameters_b", "data_gib")}
                       | {"quantization": parsed.pop("quantization")},
                       concurrency=workload["concurrency"],
                       estimated_duration_minutes=workload["estimated_duration_minutes"], **parsed)
