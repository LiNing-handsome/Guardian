from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import time
from unittest.mock import Mock

import pytest

from guardian.config import load_config
from guardian.core.task_profiler import profile_task
from guardian.core.resource_predictor import predict, estimate
from guardian.core.preflight_assessor import assess
from guardian.core.task_resource_memory import TaskMemory
from guardian.core.task_observer import TaskSampler, process_tree
from guardian.core.prediction_accuracy import comparison, detail, matching_history


@pytest.fixture
def policy():
    return load_config(Path("config"))[0]["agent"]


@pytest.fixture
def live():
    now = datetime.now(timezone.utc).isoformat()
    return {"timestamp": now, "sample_timestamps": dict.fromkeys(("cpu","memory","disk","gpu"), now),
            "device": {"system_sku":"fixture"},
            "resources": {"cpu":{"cpu_logical_threads":24,"cpu_percent":8},
                          "memory":{"memory_available_bytes":28*2**30,"memory_used_bytes":4*2**30},
                          "disk":{"volumes":[{"mountpoint":"D:\\","disk_free_bytes":500*2**30}]},
                          "gpu":{"devices":[{"gpu_percent":0,"memory":{"comparable":True,
                          "accounting_mode":"TOTAL_MINUS_FREE","free_bytes":7*2**30,"used_bytes":2**30}}]}},
            "hardware_intelligence":{"power_state":{"ac_connected":True,"source":"AC_CONNECTED"},
                 "performance_mode":{"mode":"BALANCED"}, "thermal":{"cpu":{"status":"VALID"}},
                 "fan":{"status":"VALID"}},
            "risk":{"timestamp":now,"level":"NORMAL","assessment_status":"HEALTHY"}}


@pytest.mark.parametrize("description,kind", [
    ("小型 Java 项目编译", "BUILD_TEST"), ("Maven complete build", "BUILD_TEST"),
    ("Codex 分析大型代码仓库", "CODE_ANALYSIS"), ("本地模型推理", "LOCAL_AI_INFERENCE"),
    ("大规模批量文件转换", "FILE_PROCESSING"), ("ETL", "DATA_PROCESSING"),
    ("Playwright", "BROWSER_AUTOMATION"), ("?", "UNKNOWN"),
])
def test_inference_and_privacy(description, kind):
    profile = profile_task({"description":description,"password":"private","path":"D:private"})
    assert profile["task_type"] == kind and profile["profile_source"] == "HEURISTIC"
    assert "description" not in profile and "private" not in repr(profile)
    assert profile["complexity"] == "UNKNOWN"


def test_scale_concurrency_and_cold_start(live, policy):
    a = profile_task({"task_type":"BUILD_TEST","files":12})
    b = profile_task({"task_type":"BUILD_TEST","files":8000,"concurrency":3})
    low, high = (predict(p, live, {}, policy) for p in (a,b))
    assert a["complexity"] == "LOW" and b["complexity"] == "HIGH"
    assert low["metrics"]["ram_peak"]["p90"] < high["metrics"]["ram_peak"]["p90"]
    assert high["cold_start"] and high["metrics"]["ram_peak"]["source"] == "HEURISTIC"


def test_history_statistics(policy):
    a = estimate("ram_peak", (1,2), list(range(9)), policy)
    b = estimate("ram_peak", (1,2), list(range(1,11)), policy)
    c = estimate("ram_peak", (1,2), list(range(30)), policy)
    assert a["confidence"] == "LOW" and a["source"] == "HEURISTIC"
    assert (b["p50"],b["p90"],b["confidence"],b["source"]) == (5.5,9,"MEDIUM","HISTORICAL")
    assert c["confidence"] == "HIGH"


@pytest.mark.parametrize("scenario,status", [("ready","READY"),("cold","CAUTION"),("ram","DEFER"),
    ("vram","DEFER"),("critical","DEFER"),("unknown","UNKNOWN"),("gpu_missing","UNKNOWN"),
    ("cpu_missing","UNKNOWN"),("hot_cpu_load","CAUTION"),("sensor","CAUTION"),("stale","UNKNOWN")])
def test_preflight(scenario,status,live,policy):
    kind = "LOCAL_AI_INFERENCE" if scenario in ("vram","gpu_missing") else "UNKNOWN" if scenario=="unknown" else "BUILD_TEST"
    p = profile_task({"task_type":kind,"complexity":"LOW","model_parameters_b":7,"quantization":"INT4"})
    history = {} if scenario in ("cold","unknown") else dict(ram_peak=[1]*30,cpu_peak=[5]*30,disk_temp=[2]*30)
    if scenario == "ram":
        live["resources"]["memory"]["memory_available_bytes"] = 3*2**30
    if scenario == "vram":
        live["resources"]["gpu"]["devices"][0]["memory"]["free_bytes"]=2**30
    if scenario == "gpu_missing":
        live["resources"]["gpu"]["devices"]=None
    if scenario == "cpu_missing":
        live["resources"]["cpu"]["cpu_percent"]=None
    if scenario == "hot_cpu_load":
        live["resources"]["cpu"]["cpu_percent"]=85
    if scenario == "critical":
        live["risk"]["level"]="CRITICAL"
    if scenario == "sensor":
        live["hardware_intelligence"]["thermal"]["cpu"]["status"]="UNAVAILABLE"
        history = {}
    if scenario == "stale":
        live["sample_timestamps"]={}
    prediction = predict(p,live,history,policy)
    assert assess(p,prediction,live,policy,drive="d:")["status"] == status


def test_priority_changes_advice_only(live, policy):
    p = profile_task({"task_type":"BUILD_TEST","complexity":"LOW"})
    point = predict(p,live,{},policy)
    default = assess(p,point,live,policy,drive="d:")
    urgent = assess(p|{"urgency":"IMMEDIATE","priority":"CRITICAL","interruptibility":"NON_INTERRUPTIBLE"},
                    point,live,policy,drive="d:",active_tasks=2)
    assert urgent["status"] == default["status"] and len(urgent["recommendations"]) > len(default["recommendations"])


def test_memory_transaction_legacy_lock_and_outcome(tmp_path, live, policy):
    path = tmp_path/"old.db"
    with sqlite3.connect(path) as db:
        db.execute("create table samples(payload)")
        db.execute("insert into samples values ('original')")
    db.close()
    memory = TaskMemory(path,policy)
    p = profile_task({"task_type":"BUILD_TEST","description":"PRIVATE_BODY"})
    ident = p["task_id"]
    prediction = predict(p,live,{},policy)
    assert memory.start(ident) == "OBSERVER_NOT_RUNNING"
    memory.save(p,prediction)
    with pytest.raises(sqlite3.IntegrityError):
        memory.save(p,prediction)
    assert len(memory.sessions()) == 1
    with sqlite3.connect(path) as db:
        db.execute("begin immediate")
        with pytest.raises(sqlite3.OperationalError):
            memory.heartbeat("m")
        db.rollback()
        assert db.execute("select payload from samples").fetchone()[0] == "original"
        assert "PRIVATE_BODY" not in db.execute("select profile from task_profiles").fetchone()[0]
    db.close()
    assert memory.heartbeat("m") == [] and memory.start(ident,7,1.0,"d:") == "ACTIVE"
    assert memory.outcome(ident,"COMPLETED") == "STOP_OBSERVATION_FIRST"
    assert memory.stop(ident) == "STOPPED" and memory.outcome(ident,"COMPLETED") == "RECORDED"
    assert detail(memory.sessions(ident)[0],[])["quality"]["status"] == "NO_OBSERVATION"


def test_monitor_interruption_and_concurrent_sessions(tmp_path, live, policy):
    m = TaskMemory(tmp_path/"task.db",policy)
    one,two = (profile_task({"task_type":"BUILD_TEST"}) for _ in range(2))
    for p in (one,two):
        m.save(p,predict(p,live,{},policy))
    m.heartbeat("m")
    assert m.start(one["task_id"],42,1.0)=="ACTIVE"
    assert m.start(two["task_id"],43,1.0)=="OBSERVER_BUSY"
    assert m.start(two["task_id"])=="ACTIVE"
    m.close_monitor("m")
    assert all(s["state"]=="INTERRUPTED" for s in m.sessions())


def test_pid_reuse(monkeypatch):
    from guardian.core import task_observer
    process = Mock()
    process.create_time.return_value = 20
    monkeypatch.setattr(task_observer.psutil,"Process",lambda pid:process)
    assert process_tree(25,10) is None
    process.children.assert_not_called()


def test_system_and_process_tree_are_distinct(live,monkeypatch):
    from guardian.core import task_observer
    samples = iter([{(42,1.0):(1,2**20)}, {(42,1.0):(3,2*2**20)}])
    monkeypatch.setattr(task_observer,"process_tree",lambda *args:next(samples))
    s = TaskSampler()
    at = time.time()
    session = dict(task_id="x",pid=None,born=None,drive="d:")
    assert s.measure(session,live,at)["attribution"]=="SYSTEM_LEVEL_ONLY"
    session.update(pid=42,born=1.0)
    assert s.measure(session,live,at)["tree"]["cpu_percent"] is None
    row = s.measure(session,live,at+5)
    assert row["attribution"]=="VERIFIED_PROCESS_TREE"
    assert row["tree"]["uss_growth_gib"] == 1/1024
    assert row["system"]["ram_bytes"] == 4*2**30


@pytest.mark.parametrize("actual,direction", [(1,"OVERESTIMATED"),(3,"WITHIN_BAND"),(5,"UNDERESTIMATED")])
def test_accuracy_band(actual,direction):
    assert comparison({"p50":2,"p90":4},actual)["direction"]==direction


def test_accuracy_excludes_system_and_failed_or_mismatched_samples(tmp_path, live, policy):
    m = TaskMemory(tmp_path/"task.db",policy)
    p = profile_task({"task_type":"BUILD_TEST","complexity":"LOW"})
    pred = predict(p,live,{},policy)
    ident = p["task_id"]
    m.save(p,pred)
    session = m.sessions(ident)[0] | {"outcome":"COMPLETED","state":"STOPPED","started":1,"ended":22}
    samples = [{"at":t,"attribution":"VERIFIED_PROCESS_TREE","context":pred["context"],
                "tree":{"cpu_percent":2,"uss_growth_gib":.5}, "system":{"gpu":[]}} for t in (2,7,12,17)]
    assert detail(session,samples)["actual"]["ram_peak"] == .5
    for invalid in (session | {"outcome":"FAILED"},session | {"state":"INTERRUPTED"}):
        assert detail(invalid,samples)["actual"] == {}
    assert detail(session,[s | {"attribution":"SYSTEM_LEVEL_ONLY"} for s in samples])["actual"] == {}
    assert detail(session,[s | {"context":{}} for s in samples])["actual"] == {}
    assert matching_history(m,p,pred["context"]) == {}



def test_observation_calibrates_matching_task_only(tmp_path, live, policy, monkeypatch):
    from guardian.core import task_resource_memory
    clock = [1700000000.]
    monkeypatch.setattr(task_resource_memory.time, "time", lambda: clock[0])
    memory = TaskMemory(tmp_path/"task.db", policy)
    p = profile_task({"task_type":"BUILD_TEST","complexity":"LOW"})
    pred = predict(p,live,{},policy)
    identity = p["task_id"]
    memory.save(p,pred)
    memory.heartbeat("owner")
    assert memory.start(identity,7,1.0,"d:") == "ACTIVE"
    for elapsed in (1,6,11,16,21):
        sample = {"attribution":"VERIFIED_PROCESS_TREE", "context":pred["context"],
                  "tree":{"cpu_percent":3,"uss_growth_gib":elapsed/20}, "system":{"gpu":[]}}
        memory.append("owner", [(identity,clock[0]+elapsed,sample)])
    clock[0] += 22
    memory.heartbeat("owner")
    assert memory.stop(identity) == "STOPPED"
    memory.outcome(identity,"COMPLETED")
    matched = matching_history(memory,p,pred["context"])
    assert matched == {"ram_peak":[1.05],"cpu_peak":[3],"cpu_average":[3]}
    assert matching_history(memory,p|{"concurrency":2},pred["context"]) == {}
