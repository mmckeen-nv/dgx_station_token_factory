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
        if worker == 'windows-06':
            published.update(completed_solver(folder, run))
            # A new plasma-current pointer may be saved before the next guest
            # heartbeat. Only accept the named three-file set after this run
            # began. Bind each digest to the same immutable snapshot as usual.
            published.update(plasma_pair(folder, started))
            published.update(plasma_progress(folder, run, started))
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
    # Some ESOL exports update the top-level HTML and a run-specific copy
    # without refreshing the guest pointer. Display only the matching HTML.
    # This does not certify a solver result or rewrite the supervisor pointer.
    if worker == 'windows-04' and run and scoped:
        root = next((x for x in rows if x[4]=='job-000000' and x[1]=='index.html'
                     and x[2]=='html' and x[3]>scoped[0][3] and x[5]>1024), None)
        if root:
            for row in rows:
                match = re.fullmatch(r'experiments/(run-[0-9a-f]{16})/index[\w-]*[.]html', row[1])
                if (match and row[4] == root[4] and row[2] == 'html'
                        and row[3] > scoped[0][3] and row[6] == root[6]
                        and row[5] == root[5] and match[1] != run):
                    # Render the identical copy beside its own relative image assets.
                    prefix = 'experiments/'+match[1]+'/structures/'
                    if any(x[4] == root[4] and x[1].startswith(prefix) and x[1].endswith('.svg') for x in rows):
                        return match[1], [row]
                    return match[1], [root]
    # A self-contained ESOL publication can precede a stale guest pointer.
    # Never ascribe this job-level report to the older experiment.
    if worker == 'windows-04' and run and scoped:
        report = molecular_report(rows, scoped[0][3])
        if report:
            return None, report
    return run, scoped


def molecular_report(rows, after, folder=None):
    from hashlib import sha256
    folder = folder or (Path.home() / 'work/windows-fleet-20261030/workers/windows-04/'
                        'workspace/deliverables/job-000000')
    names = ('index.html', 'predictions_fresh.csv', 'results_fresh.json', 'evidence_fresh.json')
    index = {r[1]:r for r in rows if r[4] == 'job-000000' and r[3] > after}
    manifest = 'artifact-manifest-current.json'
    try:
        path = folder / manifest
        ref = index[manifest]
        if path.resolve()!=path or not 0 < path.stat().st_size <= 1048576:
            return []
        data = path.read_bytes()
        if sha256(data).hexdigest() != ref[6]:
            return []
        declared = json.loads(data)
        if index['index.html'][2]!='html':
            return []
        for name in names:
            row = index[name]
            if (not row[5] or row[5]!=declared[name]['size']
                    or row[6]!=declared[name]['sha256']):
                return []
        return sorted([index[n] for n in names],key=lambda r:r[3],reverse=True)
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return []

def completed_solver(folder, run):
    """Honor a hash-pinned solver receipt when the guest heartbeat lags.

    The supervisor pointer still chooses the run. Only its own leaf files
    qualify. The catalog checks the hashes against the stored bytes again.
    """
    directory = folder / 'experiments' / run
    receipt = directory / 'completed.json'
    try:
        if (directory.is_symlink() or receipt.is_symlink()
                or receipt.stat().st_size > 65536):
            return {}
        completed = json.loads(receipt.read_bytes())
        items = completed['artifacts']
        if completed['run'] != run or not isinstance(items, list) or not 0 < len(items) <= 32:
            return {}
        found = {}
        for item in items:
            name, sha = item['path'], item['sha256']
            if (not re.fullmatch(r'[a-zA-Z0-9_-]+\.(json|py|csv)', name)
                    or not re.fullmatch('[0-9a-f]{64}', sha)):
                return {}
            path = directory / name
            if path.is_symlink() or not path.is_file():
                return {}
            stamp = datetime.datetime.fromtimestamp(path.stat().st_mtime, datetime.timezone.utc)
            found[path.relative_to(folder).as_posix()] = sha, stamp.isoformat(timespec='milliseconds').replace('+00:00','Z')
        return found
    except (OSError, ValueError, TypeError, KeyError):
        return {}


def plasma_pair(folder, started):
    from hashlib import sha256
    pointer = folder / 'plasma-current.json'
    try:
        if (folder.is_symlink() or pointer.is_symlink() or not pointer.is_file()
                or pointer.stat().st_size > 16384 or (folder/'runs').is_symlink()):
            return {}
        data = pointer.read_bytes()
        links = json.loads(data)
        paths = {'baseline':'runs/baseline.json', 'candidate':'runs/candidate.json', 'solver':'runs/current.py'}
        if not isinstance(links, dict) or any(links.get(k) != v for k, v in paths.items()):
            return {}
        result = {}
        for name in ['plasma-current.json', *paths.values()]:
            path = folder / name
            if path.is_symlink() or not path.is_file():
                return {}
            stat = path.stat()
            if stat.st_mtime < started or not 0 < stat.st_size <= 16 * 1024**2:
                return {}
            stamp = datetime.datetime.fromtimestamp(stat.st_mtime, datetime.timezone.utc)
            result[name] = sha256(path.read_bytes()).hexdigest(), stamp.isoformat(timespec='milliseconds').replace('+00:00','Z')
        return result if data == pointer.read_bytes() else {}
    except (OSError, ValueError, OverflowError):
        return {}

def plasma_progress(folder, run, started):
    """Show current in-progress guest solver artifacts without marking the run complete."""
    root = folder / 'experiments' / run
    if any(p.is_symlink() for p in (folder, root.parent, root)):
        return {}
    def candidates():
        for parent in (root, root / 'runs'):
            if parent.is_symlink() or not parent.is_dir():
                continue
            for path in parent.glob('*.json'):
                if not re.fullmatch(r'(?:candidate|baseline|progress|summary)[a-zA-Z0-9_.-]*[.]json', path.name):
                    continue
                try:
                    if path.is_symlink() or not path.is_file():
                        continue
                    stat = path.stat()
                    if stat.st_mtime >= started and 0 < stat.st_size <= 16000000:
                        yield stat.st_mtime, path, stat
                except OSError:
                    continue
    files = {}
    for saved, path, stat in sorted(candidates(), reverse=True)[:8]:
        try:
            key = (str(path), stat.st_ino, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size)
            digest, _ = _plasma_digest(*key)
            if not digest or path.is_symlink() or path.stat() != stat:
                continue
            stamp = datetime.datetime.fromtimestamp(saved, datetime.timezone.utc)
            files[path.relative_to(folder).as_posix()] = digest, stamp.isoformat(timespec='milliseconds').replace('+00:00', 'Z')
        except (OSError, ValueError, TypeError, RecursionError):
            continue
    return files


from functools import lru_cache


@lru_cache(maxsize=32)
def _plasma_digest(name, inode, modified, changed, size):
    import hashlib
    with open(name, 'rb') as stream:
        data = stream.read(size + 1)
    if len(data) != size:
        return None, False
    obj = json.loads(data)
    if not isinstance(obj, dict):
        return None, False
    frames = obj.get('snapshots')
    field = isinstance(frames, list) and len(frames) >= 2 and isinstance(frames[0], dict) and 'field' in frames[0]
    return hashlib.sha256(data).hexdigest(), field


def plasma_field(rows):
    """Use only fields matched to the published bytes, never synthetic frames."""
    for row in sorted(rows, key=lambda r: r[3], reverse=True):
        name = row[1]
        if name == 'runs/candidate.json':
            return row
        if not re.fullmatch(r'experiments/run-[0-9a-f]{16}/(?:runs/)?candidate[\w.-]*[.]json', name):
            continue
        folder = Path.home() / 'work/windows-fleet-20261030/workers/windows-06/workspace/deliverables/job-000000'
        path = folder / name
        try:
            if path.is_symlink() or path.resolve() != path:
                continue
            stat = path.stat()
            if stat.st_size != row[5] or stat.st_size > 16000000:
                continue
            digest, field = _plasma_digest(str(path), stat.st_ino, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size)
            if field and digest == row[6]:
                return row
        except (OSError, ValueError, TypeError, RecursionError):
            continue
    return None
