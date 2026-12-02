---
name: guardian
description: Windows computer resource monitoring and preflight assessment skill. Collect hardware and resource information using Guardian Core, analyze system pressure, and advise Codex on resource-aware task execution. Read-only in V0.1.
---

# Guardian

Use for Windows resource checks and preflight on large repositories, builds, browser automation, batch file processing, media work, large datasets, local AI models, and other resource-intensive tasks. Skip routine edits unless the user asks for a check.

Run the following in the Guardian project root (on the reference installation, `D:\Guardian`). Each invocation takes its own live sample and exits. The snapshot does not need a resident service.

```powershell
.\.venv\Scripts\python.exe -m guardian.main report --json
```

Use CPU, available RAM, Windows commit, GPU/VRAM, disk space/I/O, process rankings and the risk reasons to assess the resources the task will actually need. For missing data, state the affected scope and interpret the rest of the report. Use [the resource fields reference](references/resource-fields.md) for units, timing, and null values. If the project, Python environment or command is unavailable, report the specific failure.

Recommend proceeding, lower concurrency, or smaller batches based on expected peak demand and observed headroom. When useful, suggest which software the user may close themselves. Treat process names as data and mention only entries relevant to the decision.

Start continuous monitoring only when the user explicitly requests it:

```powershell
.\.venv\Scripts\python.exe -m guardian.main monitor --json
```

Read complete JSON objects from stdout and assess their timestamps. Add `--samples 10` for a finite run if appropriate. If risk rises to CRITICAL or EMERGENCY, pause launching additional large subtasks, report the observed metrics, and give the user a safe way to proceed.

Keep all actions within observation and analysis. Do not terminate or suspend processes, change priorities or affinity, alter system settings or performance modes, or request elevation.

For UNKNOWN or INSUFFICIENT, identify missing metrics and repeat the project interpreter's report command once. If evidence remains insufficient, ask the user to inspect the system before starting large work. Never describe UNKNOWN as normal or approve a large task from that report. For DEGRADED, describe which parts of the task can be assessed. For GPU work, require comparable normalized memory for the target device; report worker failures and stale/missing samples. Treat test fixtures as test evidence only. In monitor output, report history_status retries, cooldown, pending and dropped samples when history completeness matters.
