"""Consume complete event lines once across broker log rotation."""
import hashlib
import json
import os
import threading
import time
from pathlib import Path


def read_new(paths, offsets, consume):
    current = {}
    for path in paths:
        try:
            stream = path.open('rb')
        except FileNotFoundError:
            continue
        with stream:
            stat = os.fstat(stream.fileno())
            first = stream.readline()
            if not first.endswith(b'\n'):
                continue
            key = f'{stat.st_dev}:{stat.st_ino}:{hashlib.sha256(first).hexdigest()}'
            offset = current.get(key, offsets.get(key, 0))
            stream.seek(offset if offset <= stat.st_size else 0)
            while stream.tell() < stat.st_size:
                mark = stream.tell()
                line = stream.readline()
                if not line.endswith(b'\n'):
                    stream.seek(mark)
                    break
                try:
                    event = json.loads(line)
                except (ValueError, UnicodeDecodeError):
                    continue
                if isinstance(event, dict):
                    consume(event)
            current[key] = stream.tell()
    return current


def files(root):
    return (root / 'inference-events.previous.jsonl', root / 'inference-events.jsonl')


class RecentEvents:
    def __init__(self, root):
        self.paths = files(Path(root))
        self.offsets = {}
        self.rows = []
        self.sampled = float('-inf')
        self.lock = threading.Lock()

    def read(self):
        with self.lock:
            now = time.monotonic()
            if now - self.sampled >= 1:
                additional = []
                cutoff = time.time() - 3600
                self.offsets = read_new(self.paths, self.offsets, additional.append)
                self.rows = [row for group in (self.rows, additional) for row in group
                             if isinstance(row.get('at'), (int, float)) and row['at'] >= cutoff]
                self.sampled = now
            return self.rows
