"""Remove obsolete process scratch only from completed concurrency-lab runs."""
from pathlib import Path
import json
import os
import re
import time

WORKER = 'hermes-07'
JOB = 'job-900001'
RUN = re.compile(r'turn([0-9]+)$')
SHARD = re.compile(r'dd([0-9]+)_[A-Za-z0-9_-]+$')
# These are per-process coordination files. Preserve raw observations, numerical
# results, operator stdout/stderr, validation reports, and all other artifacts.
SCRATCH = re.compile(r'(?:pid_[0-9]+|heartbeat_[0-9]+(?:_[0-9]+)?|intxn_[0-9]+)\.json(?:\.tmp)?$')


def gather(root):
    primary = root / 'artifact-manifest.json'
    meta = json.loads(primary.read_bytes())
    if meta.get('worker') != WORKER or meta.get('task') != JOB:
        raise ValueError('Unexpected publication identity')
    entry = (root / meta['entrypoint']).resolve()
    if not entry.is_relative_to(root.resolve()) or entry.stat().st_size > 32 * 1024**2:
        raise ValueError('Unknown presentation')
    text = entry.read_text(errors='replace') + json.dumps(meta)
    handoff = root.parent.parent / 'HANDOFF.md'
    if handoff.is_file():
        text += handoff.read_text(errors='replace')
    dirs = {}
    completed = set()
    for path in (root / 'raw').iterdir():
        match = RUN.fullmatch(path.name)
        if not match or path.is_symlink() or not path.is_dir():
            continue
        turn = int(match[1])
        dirs[turn] = path
        receipt = path / f'turn{turn}_validation.json'
        try:
            if receipt.is_symlink() or receipt.stat().st_size > 2**20:
                continue
            data = json.loads(receipt.read_bytes())
            if (data.get('worker') == WORKER and data.get('task') == JOB and data.get('turn') == turn
                and (data.get('ALL_OK') is True or data.get('all_ok') is True or
                     'ALL_OK' in str(data.get('validation', '')))):
                completed.add(turn)
        except (OSError, ValueError, AttributeError):
            continue
    keep = set(sorted(completed, reverse=True)[:3]) | set(sorted(dirs, reverse=True)[:3])
    for path in meta.get('evidence_sha256', {}):
        m = re.match(r'raw/turn([0-9]+)/', path)
        if m:
            keep.add(int(m[1]))
    # A drill-down that names this shard must stay replayable in the viewer.
    pinned = set(re.findall(r'\bdd[0-9]+_[A-Za-z0-9_-]+', text))
    stamp = primary.stat().st_mtime_ns
    return [(dirs[t], t) for t in sorted(completed - keep)], pinned, stamp


def retire(root, apply=False, budget=40000, cursor=None):
    if any(not (root / name).is_dir() or (root / name).is_symlink() for name in ('.', 'raw')):
        return {'skipped':'no active raw output'}
    if (root / 'artifact-manifest.json').is_symlink():
        return {'skipped':'invalid manifest'}
    try:
        runs, pins, stamp = gather(root)
    except (FileNotFoundError, NotADirectoryError):
        return {'skipped':'publication changing'}
    cutoff = time.time() - 3600
    candidates = removed = inspected = 0
    primary = root / 'artifact-manifest.json'
    shards = []
    for run, turn in runs:
        for shard in run.iterdir():
            match = SHARD.fullmatch(shard.name)
            if (match and int(match[1]) == turn and shard.name not in pins
                    and not shard.is_symlink() and shard.is_dir()):
                shards.append(shard)
    shards.sort()
    skip = cursor.read_text().strip() if cursor and cursor.exists() else ''
    shards = [p for p in shards if str(p) > skip] + [p for p in shards if str(p) <= skip]
    last = None
    for shard in shards:
        if inspected >= budget or primary.stat().st_mtime_ns != stamp:
            break
        # Skip a recently used shard without comparing directory mtime:
        # pruning itself changes that timestamp. File age is checked individually.
        with os.scandir(shard) as entries:
            for item in entries:
                inspected += 1
                if not SCRATCH.fullmatch(item.name) or not item.is_file(follow_symlinks=False):
                    continue
                try:
                    if item.stat(follow_symlinks=False).st_mtime >= cutoff:
                        continue
                    candidates += 1
                    if apply:
                        os.unlink(item.path)
                        removed += 1
                except FileNotFoundError:
                    continue
        last = shard
    if cursor and apply and last:
        tmp = cursor.with_suffix('.tmp')
        tmp.write_text(str(last))
        os.replace(tmp, cursor)
    return {'shards':len(shards),'eligible':candidates,'retired':removed,'entries_checked':inspected}


if __name__ == '__main__':
    import argparse
    p=argparse.ArgumentParser()
    p.add_argument('--apply',action='store_true')
    a=p.parse_args()
    for label,base in [('worker',Path('__DGX_STATE_ROOT__/workers')),('mirror',Path('__DGX_SERVICE_ROOT__/fleet/workers'))]:
        root=base/WORKER/'workspace/deliverables'/JOB
        cursor=Path('__DGX_SERVICE_ROOT__/state/publication-retention')/(label+'.cursor')
        print(label,retire(root,a.apply,cursor=cursor),flush=True)
