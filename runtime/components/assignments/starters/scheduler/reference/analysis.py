import math

def _p95(vals):
    if not vals:
        return 0.0
    n = len(vals)
    idx = math.ceil(0.95 * n) - 1
    if idx < 0:
        idx = 0
    if idx >= n:
        idx = n - 1
    s = sorted(vals)
    return s[idx]

def summarize(records):
    if not records:
        return {
            "completed": 0,
            "makespan": 0.0,
            "utilization": 0.0,
            "mean_wait": 0.0,
            "p95_turnaround": 0.0,
            "per_project": {},
        }
    n = len(records)
    arrivals = [r["arrival"] for r in records]
    finishes = [r["finish"] for r in records]
    durations = [r["duration"] for r in records]
    waits = [r["wait"] for r in records]
    turnarounds = [r["turnaround"] for r in records]
    earliest = min(arrivals)
    makespan = max(finishes) - earliest
    total_dur = sum(durations)
    utilization = total_dur / makespan if makespan > 0 else 0.0
    mean_wait = sum(waits) / n
    p95_t = _p95(turnarounds)
    per_project = {}
    projects = {}
    for r in records:
        projects.setdefault(r["project"], []).append(r)
    for proj, rs in projects.items():
        ws = [r["wait"] for r in rs]
        ts = [r["turnaround"] for r in rs]
        per_project[proj] = {
            "count": len(rs),
            "mean_wait": sum(ws) / len(ws),
            "p95_turnaround": _p95(ts),
        }
    return {
        "completed": n,
        "makespan": makespan,
        "utilization": utilization,
        "mean_wait": mean_wait,
        "p95_turnaround": p95_t,
        "per_project": per_project,
    }
