"""Retire mirror files withdrawn by a worker after three further published turns."""
import json
import os
from pathlib import Path
import sqlite3
import stat
import time

ROOT = Path('__DGX_SERVICE_ROOT__')
WORKERS = Path('__DGX_STATE_ROOT__/workers')
POLICY = ROOT / 'state/publication-retention'
SKIP = {'node_modules', '__pycache__', 'state', 'logs'}


def fingerprint(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if stat.S_ISREG(info.st_mode):
        return (info.st_size, info.st_mtime_ns)


def inventory(root):
    for location, folders, files in os.walk(root, followlinks=False):
        base = Path(location)
        folders[:] = [name for name in folders if name not in SKIP and
                      not name.startswith('.') and not (base / name).is_symlink()]
        for name in files:
            if name.startswith('.') or name.endswith(('.publishing', '.part', '.tmp')):
                continue
            path = base / name
            if (attrs := fingerprint(path)) is not None:
                yield path.relative_to(root).as_posix(), attrs


def maintain(worker, state, catalog):
    job = state.get('task')
    if job != 'job-900001' or state.get('publication') != 'fresh-local-files':
        return 0
    turn = state.get('turn')
    if type(turn) is not int or turn < 1:
        return 0
    if state.get('local_files', 0) > 12000:
        return 0  # The concurrency lab has a dedicated streaming scratch policy.
    source = WORKERS / worker / 'workspace/deliverables' / job
    mirror = ROOT / 'fleet/workers' / worker / 'workspace/deliverables' / job
    if not source.is_dir() or not mirror.is_dir() or source.is_symlink() or mirror.is_symlink():
        return 0
    path = POLICY / (worker + '.json')
    previous = json.loads(path.read_text()) if path.exists() else {}
    if previous.get('turn') == turn:
        return 0
    manifest = 'artifact-manifest.json'
    source_manifest = fingerprint(source / manifest)
    if not source_manifest or source_manifest != fingerprint(mirror / manifest):
        return 0
    with (source / manifest).open('rb') as original, (mirror / manifest).open('rb') as copy:
        while chunk := original.read(65536):
            if chunk != copy.read(len(chunk)):
                return 0
    sequence = previous.get('sequence', 0) + 1
    # A counter rewind denotes a new worker epoch. Establish fresh ownership.
    entries = previous.get('entries', {}) if previous.get('turn', 0) < turn else {}
    for index, (name, attrs) in enumerate(inventory(source)):
        if index >= 12000:
            return 0
        if fingerprint(mirror / name) == attrs:
            entries[name] = [*attrs, sequence]
    removed = 0
    cutoff = (time.time() - 1800) * 1e9
    stale = [name for name, (size, mtime, seen) in entries.items()
             if sequence - seen > 3 and mtime < cutoff]
    indexed = set()
    if stale:
        indexed = {row[0] for row in catalog.execute(
            'SELECT path FROM current_artifacts WHERE worker=? AND task=?', (worker, job))}
    for name in stale:
        dst = mirror / name
        if name in indexed or (source / name).exists() or dst.resolve() != dst:
            continue
        if fingerprint(source / manifest) != source_manifest:
            return removed
        if fingerprint(dst) == tuple(entries[name][:2]):
            dst.unlink(missing_ok=True)
            removed += 1
        entries.pop(name, None)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps({'turn': turn, 'sequence': sequence, 'entries': entries},
                              separators=(',', ':')))
    os.replace(tmp, path)
    return removed


def main():
    POLICY.mkdir(exist_ok=True)
    db = sqlite3.connect((ROOT / 'outputs/catalog/catalog.sqlite').as_uri() + '?mode=ro', uri=True)
    states = json.loads((ROOT / 'state/workers.json').read_text())
    removed = 0
    for worker, state in states.items():
        if worker == 'ubuntu-06' or not worker.replace('-', '').isalnum():
            continue
        try:
            removed += maintain(worker, state, db)
        except (FileNotFoundError, NotADirectoryError):
            continue  # A publication changed during the scan. Retry on the next tick.
    db.close()
    print(f'{removed} withdrawn mirror files retired')


if __name__ == '__main__':
    main()
