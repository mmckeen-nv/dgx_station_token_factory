"""Stream new broker receipts and restore outstanding requests on viewer reconnect."""
import json
import os
import time
from pathlib import Path

from local_telemetry import PATH
from reply_stream import SAMPLES, TOKENS_PER_BALL, token_groups


def rows(stream):
    while True:
        offset = stream.tell()
        line = stream.readline()
        if not line or not line.endswith(b'\n'):
            stream.seek(offset)
            break
        try:
            yield json.loads(line)
        except ValueError:
            continue


def flights(event):
    kind = event.get('kind')
    request_id = event.get('request_id')
    if not request_id:
        return
    if kind == 'request':
        kinds = [event.get('routing', {}).get('inbound_kind', 'request')]
    elif kind == 'reply_start':
        kinds = ['reply_start']
    elif kind == 'complete':
        kinds = ['output']
        if event.get('reasoning_stream'):
            kinds.append('reasoning')
        kinds.extend(['tool_call'] * (event.get('tool_call_count') or 0))
        kinds.append('complete')
    elif kind in ('end', 'cancelled'):
        kinds = ['complete']
    else:
        return
    for index, stage in enumerate(kinds):
        yield {**event, 'id': f'{request_id}:{stage}:{index}', 'kind': stage, 'at': int(event['at'] * 1000)}


def serve(output, path=PATH):
    def send(name, data):
        header = 'event: ' + name + '\n' if name else ''
        output.write((header + 'data: ' + json.dumps(data, separators=(',', ':')) + '\n\n').encode())

    stream = path.open('rb') if path.exists() else None
    try:
        now = time.time()
        pending = {}
        streaming = {}
        joined_at = int(now * 1000)

        def observe(event, restoring=False):
            rid = event.get('request_id')
            kind = event.get('kind')
            if kind == 'server_started':
                pending.clear()
                streaming.clear()
            elif rid and kind == 'request':
                pending[rid] = next(flights(event))
            elif rid and kind == 'reply_start':
                pending.pop(rid, None)
                if event.get('token_block') == TOKENS_PER_BALL:
                    streaming[rid] = [event, None if restoring else 0]
            elif kind in ('complete', 'end', 'cancelled'):
                pending.pop(rid, None)
                streaming.pop(rid, None)

        def progress(rid, tokens, at, *, prime=False, live_sample=False):
            if type(tokens) is not int or tokens < 0:
                return
            state = streaming[rid]
            group = token_groups(tokens)
            previous = state[1]
            if previous is None and live_sample and not prime and at >= joined_at:
                # No token group had been published when this viewer joined.
                previous = 0
            if previous is not None and group <= previous:
                return
            if prime or previous is None or at < joined_at:
                state[1] = group
                return
            if time.time()*1000-at > 1500:
                # Retain the last transmitted watermark for the next fresh sample.
                return
            state[1] = group
            event = state[0]
            send('', {'id': f'{rid}:reply_progress:{group}', 'request_id': rid,
                      'kind': 'reply_progress', 'worker': event['worker'], 'model': event['model'],
                      'at': at, 'groups': group - previous, 'meter_tokens': tokens})

        def forward(event):
            rid = event.get('request_id')
            # The last sample file may already be gone, especially for short replies.
            # Flush only tokens observed during generation, before the terminal event.
            if rid in streaming and event['kind'] in ('complete', 'end', 'cancelled'):
                progress(rid, event.get('meter_tokens'), int(event['at'] * 1000))
            observe(event)
            for flight in flights(event):
                send('', flight)

        def send_samples(prime=False):
            for rid in streaming:
                try:
                    sample = json.loads((SAMPLES / rid).read_bytes())
                except (OSError, ValueError):
                    continue
                if isinstance(sample, dict) and type(sample.get('at')) is int:
                    progress(rid, sample.get('tokens'), sample['at'], prime=prime, live_sample=True)

        def restore(history):
            for event in rows(history):
                if now - 1860 <= event.get('at', 0) <= now:
                    observe(event, restoring=True)

        previous = path.with_suffix('.previous.jsonl')
        if previous.exists():
            with previous.open('rb') as history:
                restore(history)
        if stream:
            restore(stream)
        send_samples(prime=True)
        send('ready', {'serverNow': int(time.time() * 1000)})
        send('inflight', [{'worker': e['worker'], 'model': e['model'], 'request_id': e['request_id'],
                           'kind': e['kind'], 'at': e['at']} for e in pending.values()])
        output.flush()
        for tick in range(600):
            time.sleep(.2)
            # Drain the old descriptor before switching to the next log at rotation.
            if stream:
                for event in rows(stream):
                    forward(event)
            if path.exists() and (stream is None or os.fstat(stream.fileno()).st_ino != path.stat().st_ino):
                if stream:
                    for event in rows(stream):
                        forward(event)
                    stream.close()
                stream = path.open('rb')
            send_samples()
            if tick % 25 == 0:
                output.write(b': heartbeat\n\n')
            output.flush()
    finally:
        if stream:
            stream.close()
