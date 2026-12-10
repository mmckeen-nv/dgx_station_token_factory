"""Sample actual streamed output. Keep only cumulative generated-token counts and timestamps."""
import json
import os
import time
from pathlib import Path

SAMPLES = Path('/run/tokenfactory-reply-samples')
TOKENS_PER_BALL = 16
WRITE_INTERVAL = 0.15


def token_groups(tokens):
    # The first token already has its own start signal.
    return max(0, (tokens - 1) // TOKENS_PER_BALL)


def generated(choices):
    for choice in choices:
        delta = choice.get('delta') or {}
        if any(delta.get(k) for k in ('content', 'reasoning', 'reasoning_content', 'refusal')):
            return True
        for call in delta.get('tool_calls') or ():
            function = call.get('function') or {}
            if function.get('name') or function.get('arguments'):
                return True
    return False


class ReplyStream:
    def __init__(self, fields, record):
        self.fields = {key: fields[key] for key in ('request_id', 'worker', 'model')}
        self.record = record
        self.started = False
        self.next_sample = 0
        self.sequence = 0
        self.tokens = None
        self.path = SAMPLES / self.fields['request_id']

    def forwarded(self, now, tokens):
        # The engine may release several generated tokens in a single SSE delta.
        if type(tokens) is int and tokens >= 0:
            self.tokens = max(self.tokens or 0, tokens)
        try:
            if not self.started:
                self.record('reply_start', token_block=TOKENS_PER_BALL, **self.fields)
                self.started = True
            groups = token_groups(self.tokens or 0)
            if groups <= self.sequence or now < self.next_sample:
                return
            self.next_sample = now + WRITE_INTERVAL
            SAMPLES.mkdir(mode=0o750, exist_ok=True)
            tmp = self.path.with_suffix('.tmp')
            tmp.write_text(json.dumps({'tokens': self.tokens, 'at': int(time.time() * 1000)}))
            os.replace(tmp, self.path)
            self.sequence = groups
        except OSError:
            # A visualization failure must never interrupt a worker's response.
            return

    def close(self):
        if self.next_sample:
            for path in (self.path, self.path.with_suffix('.tmp')):
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass


def prune_stale():
    if SAMPLES.is_dir():
        for path in SAMPLES.iterdir():
            try:
                if time.time() - path.stat().st_mtime > 3600:
                    path.unlink(missing_ok=True)
            except OSError:
                continue
