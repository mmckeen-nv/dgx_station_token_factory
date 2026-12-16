"""Space model admissions across independent supervisors on one Station."""
import fcntl
import json
import os
from pathlib import Path
import time

WORKERS = tuple(f'{family}-{number:02d}' for family, numbers in (
    ('hermes',range(7,11)),('opencode',range(1,8)),('openclaw',range(1,8)),
    ('ubuntu',range(1,6)),('windows',range(1,7)),('cfd',[1])) for number in numbers)


def reserve(state, worker, now, gap):
    # One fixed phase per demo at cold start and after long idle periods.
    # Interleave harnesses. The same position is used on both platforms.
    if state.get('last', now) > now or state.get('next', now) > now + gap*len(WORKERS)*3:
        state.clear()  # monotonic clock restarted
    state['last'] = now
    due = max(now, state.get('next', now))
    seen = state.setdefault('seen', {})
    if worker in WORKERS:
        phase = (WORKERS.index(worker)*13 % len(WORKERS)) / len(WORKERS)
        if now - seen.get(worker, -1000) >= 60:
            epoch = state.setdefault('epoch', now)
            due = max(due, epoch + phase * gap * len(WORKERS))
            # When returning from cooldown use a fresh, bounded phase.
            if now - epoch >= gap * len(WORKERS):
                due = max(due, now + phase * gap * 2)
        seen[worker] = now
    state['next'] = due + gap
    return due


def pace(worker, folder, default_gap):
    gap = float(os.environ.get('SWARM_START_GAP_S', default_gap))
    if not 0 < gap <= 1:
        return 0.0
    start = time.monotonic()
    path = Path(folder) / 'dispatch-slots.json'
    with path.open('a+') as ledger:
        fcntl.flock(ledger, fcntl.LOCK_EX)
        ledger.seek(0)
        try:
            state = json.load(ledger)
        except ValueError:
            state = {}
        due = reserve(state, worker, time.monotonic(), gap)
        ledger.seek(0)
        ledger.truncate()
        json.dump(state, ledger)
        ledger.flush()
    # No mutex held during a wait, tokenizer call or generation.
    time.sleep(max(0, due - time.monotonic()))
    return time.monotonic() - start
