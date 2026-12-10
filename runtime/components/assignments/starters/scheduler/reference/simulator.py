import math
import random

VALID_POLICIES = {"fifo", "sjf", "round_robin"}

def _validate_job(job, seen):
    if not isinstance(job, dict):
        raise ValueError("job must be dict")
    if "id" not in job or "project" not in job or "arrival" not in job or "duration" not in job:
        raise ValueError("missing fields")
    jid = job["id"]
    proj = job["project"]
    if not isinstance(jid, str) or not jid:
        raise ValueError("id must be nonempty string")
    if not isinstance(proj, str) or not proj:
        raise ValueError("project must be nonempty string")
    if jid in seen:
        raise ValueError("duplicate id")
    arr = job["arrival"]
    dur = job["duration"]
    if isinstance(arr, bool) or not isinstance(arr, (int, float)):
        raise ValueError("arrival must be finite number")
    if isinstance(dur, bool) or not isinstance(dur, (int, float)):
        raise ValueError("duration must be finite number")
    if not math.isfinite(arr) or arr < 0:
        raise ValueError("arrival invalid")
    if not math.isfinite(dur) or dur <= 0:
        raise ValueError("duration invalid")
    seen.add(jid)

def simulate(jobs, policy, quantum=5):
    if policy not in VALID_POLICIES:
        raise ValueError("unknown policy")
    if isinstance(quantum, bool) or not isinstance(quantum, (int, float)):
        raise ValueError("quantum invalid")
    if not math.isfinite(quantum) or quantum <= 0:
        raise ValueError("quantum invalid")
    # validate
    seen = set()
    jobs_list = list(jobs)
    for j in jobs_list:
        _validate_job(j, seen)
    # copy with index
    n = len(jobs_list)
    if n == 0:
        return []
    # state
    # remaining durations
    remaining = [float(j["duration"]) for j in jobs_list]
    arrival = [float(j["arrival"]) for j in jobs_list]
    start = [None] * n
    finish = [None] * n
    # ready queue for round robin holds indices
    # We'll simulate event-driven.
    if policy == "fifo":
        # nonpreemptive by arrival then input order
        # sort ready by arrival then index, but idle jumps
        order = sorted(range(n), key=lambda i: (arrival[i], i))
        t = 0.0
        for i in order:
            if t < arrival[i]:
                t = arrival[i]
            start[i] = t
            t += remaining[i]
            finish[i] = t
    elif policy == "sjf":
        t = 0.0
        completed = 0
        done = [False]*n
        # ready set
        while completed < n:
            ready = [i for i in range(n) if not done[i] and arrival[i] <= t + 1e-12]
            if not ready:
                # jump to next arrival
                nxt = min(arrival[i] for i in range(n) if not done[i])
                t = nxt
                continue
            # choose shortest ready, ties by arrival then input order
            ready.sort(key=lambda i: (remaining[i], arrival[i], i))
            i = ready[0]
            if start[i] is None:
                start[i] = t
            t += remaining[i]
            remaining[i] = 0
            finish[i] = t
            done[i] = True
            completed += 1
    elif policy == "round_robin":
        t = 0.0
        remaining_rr = list(remaining)
        # queue of indices
        queue = []
        # track which have arrived and enqueued
        # We process: at time t, enqueue newly arrived jobs (in arrival/input order) before re-enqueueing interrupted
        # Standard: when a job arrives during quantum, it gets enqueued before the interrupted job re-enqueue.
        # We'll do discrete event loop.
        # pointer for arrivals sorted by arrival then index
        arrival_order = sorted(range(n), key=lambda i: (arrival[i], i))
        ai = 0
        # enqueue initial arrivals at t=0? Need handle idle.
        # function to enqueue arrivals up to time t
        def enqueue_arrivals_up_to(time):
            nonlocal ai
            # collect newly arrived not yet enqueued and not finished
            # We need mark enqueued. Use a set.
            pass
        enqueued = [False]*n
        finished = [False]*n
        # We'll manage queue with arrival injection at each step.
        # initial: if no arrivals at 0, jump
        # Loop
        completed = 0
        # helper to add arrivals with arrival <= t (not enqueued, not finished)
        def add_arrivals(time):
            nonlocal ai
            # iterate arrival_order
            while ai < n and arrival[arrival_order[ai]] <= time + 1e-9:
                idx = arrival_order[ai]
                if not enqueued[idx] and not finished[idx]:
                    # enqueue
                    queue.append(idx)
                    enqueued[idx] = True
                ai += 1
        # If first arrival >0, jump
        if arrival[arrival_order[0]] > t:
            t = arrival[arrival_order[0]]
        add_arrivals(t)
        while completed < n:
            if not queue:
                # jump to next unenqueued arrival
                nxt = min(arrival[i] for i in range(n) if not finished[i] and not enqueued[i])
                t = nxt
                add_arrivals(t)
                continue
            i = queue.pop(0)
            if start[i] is None:
                start[i] = t
            # run quantum or remaining
            run = min(quantum, remaining_rr[i])
            # but new arrivals during run should be enqueued before re-enqueue of i
            # We need process arrivals that occur during (t, t+run]. They should be added before re-enqueue.
            # Determine if any arrival in (t, t+run]
            # Simple: run in one quantum, then add arrivals with arrival <= t+run, then re-enqueue i if remaining.
            t += run
            remaining_rr[i] -= run
            # add arrivals up to t
            add_arrivals(t)
            if remaining_rr[i] > 1e-12:
                # re-enqueue interrupted job after newly arrived
                queue.append(i)
            else:
                finish[i] = t
                finished[i] = True
                completed += 1
    # build records in original order
    records = []
    for i, j in enumerate(jobs_list):
        f = finish[i]
        a = arrival[i]
        d = float(j["duration"])
        rec = {
            "id": j["id"],
            "project": j["project"],
            "arrival": j["arrival"],
            "duration": j["duration"],
            "start": start[i],
            "finish": f,
            "wait": f - a - d,
            "turnaround": f - a,
        }
        records.append(rec)
    return records
