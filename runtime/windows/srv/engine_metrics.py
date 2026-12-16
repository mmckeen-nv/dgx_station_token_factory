"""Collect local vLLM engine counters without counting cache reads as prefill."""
import datetime
import math
import re
import threading
import time
import urllib.request
from collections import deque

lock = threading.Lock()
last = {}
cached = {}
cached_at = 0
WINDOW = 30
PROMPT = 'vllm:prompt_tokens_by_source_total'
DECODE = 'vllm:generation_tokens_total'
HIT = 'vllm:prefix_cache_hits_total'
QUERY = 'vllm:prefix_cache_queries_total'


def counters(text):
    values = {}
    for line in text.splitlines():
        if not line.startswith('vllm:'):
            continue
        name = line.split('{', 1)[0].split(' ', 1)[0]
        if name == PROMPT and not re.search(r'[{,]source="local_compute"[,}]', line):
            continue
        try:
            value = float(line.rsplit(' ', 1)[1])
        except ValueError:
            continue
        if math.isfinite(value):
            values[name] = values.get(name, 0) + value
    return values


def sample(key, now, values):
    history = last.setdefault(key, deque())
    names = (DECODE, PROMPT, HIT, QUERY, 'vllm:generation_tokens_created')
    if history:
        t, previous = history[-1]
        if (now <= t or now - t > WINDOW or
                any(values.get(k, 0) < previous.get(k, 0) for k in names) or
                values.get(names[-1]) != previous.get(names[-1])):
            history.clear()
    while history and now - history[0][0] > WINDOW:
        history.popleft()

    def delta(name, recent=False):
        if history and name in values:
            t, old = history[-1 if recent else 0]
            if name in old:
                return values[name] - old[name]

    def rate(name, recent=False):
        diff = delta(name, recent)
        if diff is not None:
            return diff / (now - history[-1 if recent else 0][0])

    row = dict(model=key, state='ready' if history else 'warming',
               sampledAt=datetime.datetime.now(datetime.timezone.utc).isoformat(),
               tokensPerSecond=rate(DECODE, True), prefillTokensPerSecond=rate(PROMPT),
               prefixHits=delta(HIT), prefixQueries=delta(QUERY),
               windowSeconds=now-history[0][0] if history else 0,
               kvCachePressure=values.get('vllm:kv_cache_usage_perc'),
               running=values.get('vllm:num_requests_running'),
               waiting=values.get('vllm:num_requests_waiting'))
    history.append((now, values))
    return row


def snapshot():
    global cached, cached_at
    with lock:
        now = time.monotonic()
        if cached and now - cached_at < 2:
            return cached
        models = []
        queries = hits = 0
        for key, port in [('flint', 18110), ('beam', 18112)]:
            try:
                with urllib.request.urlopen(f'http://__DGX_LOOPBACK__:{port}/metrics', timeout=2) as response:
                    v = counters(response.read().decode())
                if DECODE not in v:
                    raise ValueError('Missing engine counters')
                queries += v.get(QUERY, 0)
                hits += v.get(HIT, 0)
                models.append(sample(key, time.monotonic(), v))
            except (OSError, ValueError):
                last.pop(key, None)
                models.append(dict(model=key, state='unavailable', tokensPerSecond=None))
        rates = [m['tokensPerSecond'] for m in models if m['tokensPerSecond'] is not None]
        cached = dict(sampledAt=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                      state='ready' if rates else 'warming' if any(m['state']=='warming' for m in models) else 'unavailable',
                      tokensPerSecond=sum(rates) if rates else None,
                      cacheHitRate=hits/queries if queries else None, models=models)
        cached_at = now
        return cached
