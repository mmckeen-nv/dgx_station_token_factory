"""Publish complete worker outputs fairly. Commit the root manifest last."""
import os
from pathlib import Path
from queue import Queue
from workload_cycle import worker_lock
import shutil
import stat
import threading
import time

SKIP = {'node_modules', '__pycache__', 'state', 'logs'}


def walk(folder):
    with os.scandir(folder) as entries:
        for entry in entries:
            if entry.name.startswith('.') or entry.name in SKIP:
                continue
            if entry.is_dir(follow_symlinks=False):
                yield from walk(entry.path)
            elif entry.is_file(follow_symlinks=False):
                if not entry.name.endswith(('.tmp', '.publishing', '.part')):
                    yield Path(entry.path)


def fingerprint(info):
    return info.st_ino, info.st_size, info.st_mtime_ns


def copy_if_changed(source, target):
    before = source.lstat()
    if not stat.S_ISREG(before.st_mode) or before.st_size > 128 * 1024**2:
        return False
    try:
        old = target.lstat()
        if (stat.S_ISREG(old.st_mode) and old.st_size == before.st_size
                and abs(old.st_mtime_ns - before.st_mtime_ns) <= 1000):
            return True
    except FileNotFoundError:
        pass
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + '.publishing')
    try:
        shutil.copy2(source, tmp)
        if fingerprint(source.lstat()) != fingerprint(before):
            raise FileNotFoundError('Source changed during copy')
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)
    return True


def unlocked_sweep(src, dst):
    src, dst = Path(src), Path(dst)
    count = unstable = 0
    errors = []
    manifests = []
    root_manifest = src / 'artifact-manifest.json'
    try:
        revision = fingerprint(root_manifest.lstat()) if root_manifest.exists() else None
        for f in walk(src):
            if f.name == 'artifact-manifest.json':
                manifests.append(f)
            else:
                try:
                    count += copy_if_changed(f, dst / f.relative_to(src))
                except FileNotFoundError:
                    unstable += 1
                except OSError as exc:
                    if len(errors) < 3:
                        errors.append(str(exc))
            yield
        if (fingerprint(root_manifest.lstat()) if root_manifest.exists() else None) != revision:
            unstable += 1
        if not unstable and not errors:
            for f in sorted(manifests, key=lambda p: p == root_manifest):
                count += copy_if_changed(f, dst / f.relative_to(src))
    except FileNotFoundError:
        unstable += 1
    except OSError as exc:
        errors.append(str(exc))
    return {'local_files': count, 'publication_unstable_files': unstable,
            'publication': 'retry' if errors or unstable else 'fresh-local-files' if count else 'no-local-output-yet',
            'publication_error': '; '.join(errors[:3])[:600] or None}


def sweep(src, dst):
    src, dst = Path(src), Path(dst)
    guard = worker_lock(src.parents[2].name)
    with guard:
        identity = src.stat().st_ino if src.is_dir() else None
    work = unlocked_sweep(src, dst)
    while True:
        with guard:
            if identity is None or not src.is_dir() or identity != src.stat().st_ino:
                work.close()
                return {'publication':'waiting-for-current-run', 'local_files':0}
            try:
                next(work)
            except StopIteration as finished:
                return finished.value
        yield


def publish(src, dst):
    work = sweep(src, dst)
    try:
        while True:
            next(work)
    except StopIteration as done:
        return done.value


class FairPublisher:
    """A single writer per destination, sharing two I/O lanes across the fleet."""
    def __init__(self):
        self.queue = Queue()
        self.lock = threading.Lock()
        self.pending = set()
        self.finished = {}
        self.counts = {}
        for _ in range(2):
            threading.Thread(target=self._run, name='publication-io', daemon=True).start()

    def poll(self, src, dst):
        with self.lock:
            if dst not in self.pending:
                self.pending.add(dst)
                self.queue.put((dst, sweep(src, dst)))
            previous = self.finished.pop(dst, None)
            if previous is not None:
                return previous
            return {'publication': 'publishing', 'local_files': self.counts.get(dst, 0),
                    'publication_error': None, 'publication_unstable_files': 0}

    def _run(self):
        while True:
            dst, work = self.queue.get()
            try:
                deadline = time.monotonic() + 0.1
                for _ in range(512):
                    next(work)
                    if time.monotonic() >= deadline:
                        break
                self.queue.put((dst, work))
                continue
            except StopIteration as done:
                result = done.value
            except Exception as exc:
                result = {'publication': 'retry', 'local_files': self.counts.get(dst, 0),
                          'publication_error': str(exc)[:300], 'publication_unstable_files': 0}
            finally:
                self.queue.task_done()
            with self.lock:
                self.pending.remove(dst)
                self.finished[dst] = result
                self.counts[dst] = result['local_files']
