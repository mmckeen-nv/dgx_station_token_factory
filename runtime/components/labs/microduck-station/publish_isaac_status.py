"""Publish the existing trainer's read-only status for the Robotics guest."""

import json
import os
from html import escape
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path.home() / 'workloads'
DEST = ROOT / 'evidence/robotics-current'


def write(path, value):
    if path.exists() and path.read_text() == value:
        return
    temp = path.with_suffix(f'.{os.getpid()}.tmp')
    temp.write_text(value)
    temp.replace(path)


def refresh():
    key = (Path.home() / '.hermes-vm/isaac-training-key').read_text().strip()
    req = Request('http://__DGX_LOOPBACK__:19004/status', headers={'Authorization': f'Bearer {key}'})
    with urlopen(req, timeout=4) as response:
        reply = json.load(response)
    latest = reply.get('latest') or {}
    active = bool(reply.get('active') and reply['active'] == latest.get('id')
                  and latest.get('state') == 'training')
    summary = {
        'worker': 'ubuntu-04', 'backend': reply['backend'], 'source_commit': reply['source_commit'],
        'live_training': active, 'job': latest.get('id'), 'state': latest.get('state'),
        'parameters': latest.get('params'), 'iteration': latest.get('iteration'),
        'mean_reward': latest.get('mean_reward'), 'trainer_updated_at': latest.get('updated_at'),
    }
    DEST.mkdir(exist_ok=True, parents=True)
    data = json.dumps(summary, indent=2)
    write(DEST / 'evidence.json', data)
    write(DEST / 'index.html', '<!doctype html><meta charset=utf-8><title>MicroDuck walking</title>'
          '<main><h1>Isaac Lab training status</h1><pre>' + escape(data) + '</pre></main>')
    write(DEST / 'artifact-manifest.json', json.dumps({
        'title': 'MicroDuck walking · Isaac Lab', 'entrypoint': 'index.html',
        'artifacts': [{'path': 'index.html'}, {'path': 'evidence.json'}],
        'validation_status': 'Measurements from the Isaac Lab training service',
    }, indent=2))
    return active
