"""Bind a Linux-hosted Windows guest's shared deliverable folder to its actual experiment."""
import datetime
import json
import math
from pathlib import Path, PurePosixPath
import re


def evidence(worker, workspace=None):
    if not re.fullmatch(r'windows-0[1-6]', worker):
        raise ValueError('Unexpected guest')
    folder = workspace or (Path.home() / 'work/windows-fleet-20261030/workers' / worker /
                           'workspace/deliverables/job-000000')
    try:
        pointer = folder / 'experiments/current.json'
        if pointer.is_symlink() or pointer.stat().st_size > 160_000:
            return None, {}
        data = json.loads(pointer.read_bytes())
        started = data['started_at']
        run = data['experiment']
        if (data['owner'] != 'guest-worker-supervisor' or data['worker'] != worker
                or data['schema'] != 1 or not re.fullmatch(r'run-[0-9a-f]{16}', run)
                or type(started) not in (int, float) or not math.isfinite(started)
                or not isinstance(data['files'], list) or len(data['files']) > 256):
            return None, {}
        published = {}
        for item in data['files']:
            name, sha, saved = item['path'], item['sha256'], item['source_at']
            parts = PurePosixPath(name).parts
            if (not parts or PurePosixPath(name).is_absolute() or '..' in parts
                    or any(s.startswith('.') for s in parts) or '\\' in name
                    or not re.fullmatch(r'[a-f0-9]{64}', sha)
                    or type(saved) not in (int, float) or not math.isfinite(saved) or saved < started):
                continue
            if parts[0] == 'experiments' and (parts[1:2] == ('current.json',) or
                    (parts[1:2] and re.fullmatch(r'run-[a-f0-9]{16}', parts[1]) and parts[1] != run)):
                continue
            stamp = datetime.datetime.fromtimestamp(saved, datetime.timezone.utc)
            published[name] = sha, stamp.isoformat(timespec='milliseconds').replace('+00:00','Z')
        return run, published
    except (OSError, ValueError, OverflowError, TypeError, KeyError):
        return None, {}


def current_rows(worker, rows):
    run, files = evidence(worker)
    scoped = [
        (*row[:3], files[row[1]][1], *row[4:]) for row in rows
        if row[4] == 'job-000000' and row[1] in files and files[row[1]][0] == row[6]
    ]
    scoped.sort(key=lambda row: (row[3], row[1]), reverse=True)
    return run, scoped
