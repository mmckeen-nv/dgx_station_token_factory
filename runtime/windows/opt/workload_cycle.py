"""Turn-boundary lifecycle for completed, published Windows WSL projects."""
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import stat
import threading
import time

locks = {}


def worker_lock(worker):
    return locks.setdefault(worker, threading.RLock())


def replace_json(path, obj):
    temp = path.with_suffix('.new')
    temp.write_text(json.dumps(obj, separators=(',', ':')))
    os.replace(temp, path)


def state_file(base):
    return base/'state'/'workload-cycle.json'


def cycle_info(base):
    path = state_file(base)
    if not path.exists():
        replace_json(path, {'id':secrets.token_hex(12), 'started':time.time(), 'generation':0})
    return json.loads(path.read_text())


def instruction(info):
    return (f"\nCurrent workload run {info['id']}. When the full assigned experiment succeeds, "
            "publish its manifest, viewer and measured output. Then write run-complete.json at the "
            "job root with run (the exact run ID), result (a relative path to measured numerical, "
            "CAD or application output), and observation (what the run demonstrated). "
            "Do this only after executing and checking the workload. Partial turns resume the same work. "
            "The supervisor verifies publication and starts a fresh project after two minutes.")


def artifact(root, relative, maximum=128*1024**2):
    if not isinstance(relative,str) or not relative or Path(relative).is_absolute():
        raise ValueError('Invalid output path')
    parts = Path(relative).parts
    if not parts or any(p in ('..','.') or p.startswith('.') for p in parts):
        raise ValueError('Invalid output path')
    path = root
    for part in parts:
        path = path / part
        if path.is_symlink():
            raise ValueError('Symbolic link in output path')
    stat_result = path.stat()
    if not stat.S_ISREG(stat_result.st_mode) or not 0 < stat_result.st_size <= maximum:
        raise ValueError('Invalid output size or type')
    return path


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def recognized(base, published, info):
    src = base/'workspace/deliverables/job-900001'
    if src.resolve() != src or published.resolve() != published:
        raise ValueError('Unexpected job root')
    marker = json.loads(artifact(src,'run-complete.json',32768).read_text())
    if marker.get('run') != info['id'] or not str(marker.get('observation','')).strip():
        return False
    manifest = json.loads(artifact(src,'artifact-manifest.json',1024*1024).read_text())
    if manifest.get('worker') not in (None,base.name) or manifest.get('task') not in (None,'job-900001'):
        return False
    result = marker['result']
    if result in ('artifact-manifest.json','run-complete.json','HANDOFF.md') or result == manifest['entrypoint']:
        return False
    measured = artifact(src,result)
    if measured.stat().st_mtime < info['started'] or measured.suffix.lower() in ('.md','.txt','.log','.html','.py','.js'):
        return False
    for rel in [result,manifest['entrypoint'],'artifact-manifest.json','run-complete.json']:
        if digest(artifact(src,rel)) != digest(artifact(published,rel)):
            return False
    return True


def rotate(base, published, info):
    # Called only at a native turn boundary, under the publisher's worker lock.
    # Persist intent first so a process restart can finish either rename.
    src = base/'workspace/deliverables/job-900001'
    paths = (src,published)
    for path in paths:
        if path.resolve() != path:
            raise ValueError('Unexpected job root')
    if 'next' not in info:
        info['next'] = secrets.token_hex(12)
        replace_json(state_file(base),info)
    for path in paths:
        retired = path.with_name('.completed-'+info['id'])
        if not retired.exists():
            if path.exists():
                path.rename(retired)
        path.mkdir(exist_ok=True)
        if path == src:
            os.chown(path,1000,1000)
    # Old receipts belong to the previous native session. Commission and tool files survive.
    ws = base/'workspace'
    for name in ('HANDOFF.md','LAST-TURN-RECEIPTS.json'):
        (ws/name).unlink(missing_ok=True)
    new = {'id':info['next'],'generation':info['generation']+1,'started':time.time()}
    replace_json(state_file(base),new)
    for path in paths:
        for old in path.parent.glob('.completed-*'):
            if old.name != '.completed-'+info['id'] and not old.is_symlink() and old.is_dir():
                shutil.rmtree(old)
    return new


def at_boundary(base, published, pause, update):
    with worker_lock(base.name):
        info = cycle_info(base)
        if 'next' in info or ('ready_at' in info and time.time() >= info['ready_at']):
            if pause():
                return False
            info = rotate(base,published,info)
            update(status='ready',summary='Starting a fresh workload',run_started_at=info['started'],run_id=info['id'])
        if 'ready_at' not in info:
            try:
                complete = recognized(base,published,info)
            except (OSError,ValueError,TypeError,KeyError):
                complete = False
            if complete:
                info['ready_at'] = time.time()+120
                replace_json(state_file(base),info)
        if 'ready_at' in info:
            update(status='cooldown',summary='Workload published · next run in two minutes',
                   next_run_at=info['ready_at'],run_id=info['id'])
            return False
        return True
