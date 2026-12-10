"""Count actual Switchyard dispatches to Beam in the last five minutes."""
from collections import Counter
import json
import time

from prometheus_client.core import GaugeMetricFamily

REASONS = {
    'operator-worker-assignment': 'Worker assignment',
    'muse-stream-recovery': 'Muse stream recovery',
    'muse-tool-failure-escalation': 'Muse tool failure',
    'independent-check-failures': 'Failed validation checks',
    'long-context': 'Long context',
    'flint-tokenizer-context-guard': 'Long context',
    'switchyard-difficulty': 'Task difficulty',
    'flint-busy-spillover': 'Muse capacity',
    'flint-cooldown': 'Muse cooldown',
    'switchyard-recovery': 'Recovery',
    'switchyard-recovery-hold': 'Recovery hold',
    'switchyard-disabled-direct-beam': 'Direct Beam selection',
    'outside-canary': 'Outside routing rollout',
    'nontext-content': 'Non-text input',
}
PREFIXES = {
    'latched:': 'Retained Beam selection',
    'flint-response-escalation:': 'Muse response validation',
    'flint-unavailable:': 'Muse unavailable',
}
OTHER = 'Other recorded reason'
WINDOW = 300


def reason_label(reason):
    if reason in REASONS:
        return REASONS[reason]
    return next((label for prefix, label in PREFIXES.items() if reason.startswith(prefix)), OTHER)


def window_counts(stream, now, chunk_size=128 * 1024):
    """Read complete appended records backwards, stopping beyond the active window."""
    position = stream.seek(0, 2)
    remainder = b''
    skip_unterminated_tail = True
    since = now - WINDOW
    counts = Counter()
    while position:
        size = min(position, chunk_size)
        position -= size
        stream.seek(position)
        lines = (stream.read(size) + remainder).split(b'\n')
        remainder = lines.pop(0) if position else b''
        if skip_unterminated_tail and lines:
            lines.pop()  # Empty delimiter or a writer's unfinished last record.
            skip_unterminated_tail = False
        newest = None
        for line in lines:
            try:
                row = json.loads(line)
            except (ValueError, UnicodeError):
                continue
            if not isinstance(row, dict):
                continue
            at = row.get('at')
            if type(at) not in (int, float):
                continue
            newest = at if newest is None else max(newest, at)
            if since < at <= now and row.get('phase') == 'route' and row.get('model') == 'beam':
                reason = row.get('reason')
                counts[reason_label(reason if isinstance(reason, str) else '')] += 1
        # Allow overlap for writers that timestamp just before taking the append lock.
        if newest is not None and newest < since - 60:
            break
    return counts


class BeamRouting:
    def __init__(self, path):
        self.path = path

    def describe(self):
        yield GaugeMetricFamily('swarm_beam_routes_5m', 'Dispatches to Beam in the preceding five minutes',
                                labels=['reason'])

    def collect(self):
        metric = next(self.describe())
        try:
            with self.path.open('rb') as stream:
                counts = window_counts(stream, time.time())
        except OSError:
            yield metric
            return
        for label in sorted({*REASONS.values(), *PREFIXES.values(), OTHER}):
            metric.add_metric([label], counts[label])
        yield metric
