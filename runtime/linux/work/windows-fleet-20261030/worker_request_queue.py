"""Bounded per-worker admission; auxiliary calls wait without overlapping inference."""
from collections import deque
import threading
import time

class WorkerRequestQueue:
    def __init__(self, max_waiters=4):
        self._condition = threading.Condition()
        self._waiting = deque()
        self._active = False
        self._max_waiters = max_waiters

    def locked(self):
        with self._condition:
            return self._active

    def waiting(self):
        with self._condition:
            return len(self._waiting)

    def acquire(self, timeout=120, enabled=lambda: True, connected=lambda: True):
        deadline = time.monotonic() + timeout
        ticket = object()
        with self._condition:
            if len(self._waiting) >= self._max_waiters:
                return 'full'
            self._waiting.append(ticket)
            try:
                while True:
                    if not enabled():
                        return 'held'
                    if not connected():
                        return 'disconnected'
                    if not self._active and self._waiting[0] is ticket:
                        self._waiting.popleft()
                        self._active = True
                        return 'acquired'
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        return 'timeout'
                    self._condition.wait(min(0.25, remaining))
            finally:
                if ticket in self._waiting:
                    self._waiting.remove(ticket)
                self._condition.notify_all()

    def release(self):
        with self._condition:
            if not self._active:
                raise RuntimeError('Request gate released without an active owner')
            self._active = False
            self._condition.notify_all()
