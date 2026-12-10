"""Content-free metrics from the Linux constellation's existing worker and routing records."""
import json
import math
import os
import re
import sqlite3
import time
from pathlib import Path

import model_inventory
from beam_routing import BeamRouting
from classifier_metrics import BOUNDS
from prometheus_client.core import CounterMetricFamily, HistogramMetricFamily, GaugeMetricFamily
from prometheus_client import REGISTRY, Counter, Gauge, Histogram, start_http_server

WORK = Path(os.getenv('SWARM_WORK_ROOT', Path.home() / 'work'))
FLEET = WORK / 'autonomous-fleet-20261027'
ROUTER = WORK / 'flint-beam-routing-20261027'
WORKER = re.compile(r'(?:ubuntu|windows|openclaw|opencode|hermes)-\d{2}')
NAMES = {'flint': 'Muse-Glimmer', 'beam': 'Beam', 'glm': 'GLM', 'glm_flash': 'GLM Flash',
         'deepseek': 'DeepSeek', 'kimi': 'Kimi', 'nemotron': 'Nemotron'}
starts = {}
routes = Counter('swarm_first_routes', 'First model selections after admission', ['model'])
routing_latency = Histogram('swarm_first_route_seconds', 'Admission to first model selection', ['tier'],
                            buckets=(.002, .005, .01, .025, .05, .1, .25, .5, 1, 2, 4, 8, 16, 30, 60))
decisions = Counter('swarm_stage_decisions', 'Stage decisions by evidence, including cached verdicts', ['source'])
cloud_tokens = Counter('swarm_hosted_completion_tokens', 'Completion tokens in successful hosted receipts', ['model'])
cloud_calls = Counter('swarm_hosted_requests', 'Hosted request outcomes', ['model', 'outcome'])
worker_calls = Counter('swarm_worker_calls', 'Worker model completion receipts', ['worker', 'outcome'])
last_ok = Gauge('swarm_worker_last_success_timestamp_seconds', 'Last successful worker receipt in Unix seconds', ['worker'])
free_gpu = Gauge('swarm_head_gpu_free_bytes', 'Free GPU memory reported by Station 1 supervisor')
gpu_busy = Gauge('swarm_head_gpu_utilization_ratio', 'Station 1 GPU utilization')
admission = Gauge('swarm_sandbox_admission_limit', 'Sandbox supervisor admission slots')
source_ok = Gauge('swarm_source_readable', 'Whether a source could be read on the latest collection', ['source'])
parse_errors = Counter('swarm_invalid_records', 'Invalid telemetry records skipped', ['source'])


class ClassifierTotals:
    def collect(self):
        readable = GaugeMetricFamily('swarm_classifier_store_readable', 'Classifier totals database readable')
        try:
            db = sqlite3.connect((ROUTER/'classifier-metrics.sqlite3').as_uri() + '?mode=ro', uri=True, timeout=.15)
            try:
                rows = db.execute('SELECT outcome, bin, n, elapsed, input, output, missing FROM classifier').fetchall()
            finally:
                db.close()
        except sqlite3.Error:
            readable.add_metric([], 0)
            yield readable
            return
        readable.add_metric([], 1)
        yield readable
        calls = CounterMetricFamily('swarm_classifier_calls', 'Completed Muse HTTP attempts by client outcome', labels=['outcome'])
        counts = dict.fromkeys(('response_ok', 'invalid_response', 'request_error', 'timeout'), 0)
        cache = busy = prompt = generated = missing = 0
        elapsed = 0.
        bins = [0] * (len(BOUNDS) + 1)
        for outcome, bucket, n, seconds, inputs, outputs, absent in rows:
            if outcome == 'cached':
                cache += n
            elif outcome == 'busy':
                busy += n
            else:
                counts[outcome] += n
                bins[bucket] += n
                elapsed += seconds
                prompt += inputs
                generated += outputs
                missing += absent
        for outcome, count in counts.items():
            calls.add_metric([outcome], count)
        yield calls
        yield CounterMetricFamily('swarm_classifier_cache_hits', 'Verdict cache hits that avoided Muse', value=cache)
        yield CounterMetricFamily('swarm_classifier_busy_skips', 'Gate busy, no Muse call', value=busy)
        yield CounterMetricFamily('swarm_classifier_missing_usage', 'Muse attempts without complete token usage', value=missing)
        tokens = CounterMetricFamily('swarm_classifier_tokens', 'Tokens reported by Muse classifier responses', labels=['kind'])
        tokens.add_metric(['prompt'], prompt)
        tokens.add_metric(['generated'], generated)
        yield tokens
        latency = HistogramMetricFamily('swarm_classifier_call_seconds', 'Classifier HTTP round trip and verdict parsing, including failures')
        buckets = []
        cumulative = 0
        for bound, count in zip((*BOUNDS, '+Inf'), bins):
            cumulative += count
            buckets.append((str(bound), cumulative))
        latency.add_metric([], buckets, sum_value=elapsed)
        yield latency


def overview(row):
    rid, at = row.get('request_id'), row.get('at')
    if not rid or not isinstance(at, (float, int)):
        return
    if row.get('phase') == 'incoming':
        starts[rid] = at
    elif row.get('phase') == 'route':
        model = row.get('model')
        start = starts.pop(rid, None)
        if start is not None and model in NAMES and at >= start:
            routes.labels(NAMES[model]).inc()
            tier = NAMES[model] if model in ('beam', 'flint') else 'Hosted'
            routing_latency.labels(tier).observe(at - start)


def decision(row):
    value = (row.get('evidence') or {}).get('source')
    decisions.labels(value if value in ('llm-classifier', 'dimensions', 'override') else 'other').inc()


def hosted(row):
    model = NAMES.get(row.get('model_key')) or row.get('model')
    if not isinstance(model,str) or not re.fullmatch(r'[A-Za-z0-9._/ -]{1,150}',model):return
    if row.get('event') != 'request' or not model:
        return
    success = row.get('ok') is True
    cloud_calls.labels(model, 'ok' if success else 'failed').inc()
    count = (row.get('usage') or {}).get('completion_tokens')
    if success and isinstance(count, (int, float)) and count >= 0:
        cloud_tokens.labels(model).inc(count)


def worker_receipt(row, prefixes):
    worker = row.get('worker', '')
    if not WORKER.fullmatch(worker) or not worker.startswith(prefixes):
        return
    if isinstance(row.get('ok'), bool):
        worker_calls.labels(worker, 'ok' if row['ok'] else 'failed').inc()
        if row['ok'] and isinstance(row.get('finished_at'), (float, int)):
            last_ok.labels(worker).set(row['finished_at'])


class Tail:
    def __init__(self, name, path, accept):
        self.name, self.path, self.accept = name, path, accept
        self.handle = None
        self.first = True

    def read(self):
        stat = self.path.stat()
        if self.handle is None or os.fstat(self.handle.fileno()).st_ino != stat.st_ino:
            if self.handle is not None:
                self.handle.close()
            self.handle = self.path.open('rb')
            if self.first:
                self.handle.seek(0, os.SEEK_END)
                self.first = False
        if self.handle.tell() > stat.st_size:
            self.handle.seek(0)
        for _ in range(5000):
            line = self.handle.readline()
            if not line.endswith(b'\n'):
                self.handle.seek(-len(line), os.SEEK_CUR)
                return
            try:
                self.accept(json.loads(line))
            except (ValueError, TypeError, AttributeError, KeyError):
                parse_errors.labels(self.name).inc()


class ModelInventory:
    def __init__(self):
        self.rows=[]
        self.updated=0

    def update(self):
        if time.monotonic()-self.updated>=15:
            self.rows=model_inventory.sample('linux',ROUTER,NAMES)
            self.updated=time.monotonic()

    def collect(self):
        info=GaugeMetricFamily('swarm_model_info','Configured local and hosted models with routing state',labels=model_inventory.LABELS)
        for row in self.rows:
            info.add_metric(row,1)
        yield info


def main():
    sources = [Tail('first_route', ROUTER/'overview-events.jsonl', overview),
               Tail('decision', ROUTER/'routing-decisions.jsonl', decision),
               Tail('hosted', ROUTER/'private-routing/events.jsonl', hosted)]
    for name, base, prefixes in [('sandboxes', FLEET, ('opencode-', 'openclaw-', 'hermes-')),
                                 ('ubuntu', WORK/'vm-workloads-20261028', ('ubuntu-',)),
                                 ('windows', WORK/'windows-fleet-20261030', ('windows-',))]:
        sources.append(Tail(name, base/'model-requests.jsonl', lambda row, p=prefixes: worker_receipt(row, p)))
    for model in NAMES.values():
        routes.labels(model)
    for model in list(NAMES.values())[2:]:
        cloud_tokens.labels(model)
    inventory=ModelInventory()
    REGISTRY.register(inventory)
    REGISTRY.register(BeamRouting(ROUTER/'overview-events.jsonl'))
    REGISTRY.register(ClassifierTotals())
    start_http_server(39092, addr='__DGX_LOOPBACK__')
    while True:
        inventory.update()
        now = time.time()
        for source in sources:
            try:
                source.read()
                source_ok.labels(source.name).set(1)
            except OSError:
                source_ok.labels(source.name).set(0)
        for key, stamp in list(starts.items()):
            if now - stamp > 3600:
                starts.pop(key, None)
        try:
            p = FLEET/'status.json'
            if now - p.stat().st_mtime > 60:
                raise ValueError('stale status')
            data = json.loads(p.read_bytes())
            free_gpu.set(data['health']['free_gpu_mib'] * 1024**2)
            gpu_busy.set(data['health']['gpu_utilization'] / 100)
            admission.set(data['model_admission_limit'])
            source_ok.labels('supervisor').set(1)
        except (OSError, KeyError, TypeError, ValueError):
            for metric in (free_gpu, gpu_busy, admission):
                metric.set(math.nan)
            source_ok.labels('supervisor').set(0)
        time.sleep(2)


if __name__ == '__main__':
    main()
