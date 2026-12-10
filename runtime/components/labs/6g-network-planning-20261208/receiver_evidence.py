"""Bind the serving transmitter and its traced geometry to each saved search step."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import numpy as np

from plan_network import write_atomic

ROOT = Path(__file__).resolve().parent


def load_paths(plan, out, source=None):
    expected = plan['links_sha256']
    local = out/'receiver-rays.json'
    cache = ROOT/'network-cache'/f"{plan['city']}-{plan['seed']}-{plan['samples_per_site']}"
    choices = [local, cache/'receiver-rays.json']
    if source is not None:
        choices.insert(1,source/'receiver-rays.json')
    for path in choices:
        if path.is_file():
            raw = path.read_bytes()
            data = json.loads(raw)
            if data.get('schema') == 1 and data.get('links_sha256') == expected:
                return data['paths'], raw
    # Existing jobs saved only aggregate gains. Replay the original trace in the
    # same bounded worker. trace_sites verifies every count and gain before saving.
    env = os.environ.copy()
    if 'DRJIT_LIBLLVM_PATH' not in env:
        llvm = '19' if Path('/state/city-radio-runtime/.venv/bin/python').is_file() else '20'
        env['DRJIT_LIBLLVM_PATH'] = f'/usr/lib/aarch64-linux-gnu/libLLVM.so.{llvm}.1'
    subprocess.run([sys.executable,str(ROOT/'bounded_cpu.py'),sys.executable,str(ROOT/'trace_sites.py'),
                    str(ROOT/'data-v2'/(plan['city']+'.json')),str(out),'--seed',str(plan['seed']),
                    '--samples',str(plan['samples_per_site'])],env=env,check=True)
    raw = local.read_bytes()
    data = json.loads(raw)
    if data['links_sha256'] != expected or data['schema'] != 1:
        raise ValueError('Ray trace is bound to different links')
    return data['paths'], raw


def replay(plan, out, source=None):
    raw_links = (out/'links.json').read_bytes()
    if hashlib.sha256(raw_links).hexdigest() != plan['links_sha256']:
        raise ValueError('Receiver replay and planner use different link matrices')
    links = json.loads(raw_links)
    paths, raw = load_paths(plan,out,source)
    gains = np.asarray(links['gains'])
    counts = np.asarray([[len(link) for link in site] for site in paths])
    ray_gains = np.asarray([[sum(p['gain'] for p in link) for link in site] for site in paths])
    if (not np.array_equal(counts,links['paths']) or gains.shape != ray_gains.shape
            or not np.allclose(gains,ray_gains,atol=0,rtol=1e-6)):
        raise ValueError('Ray geometry does not reproduce the published links')
    serving = []
    for row in plan['history']:
        powers = gains[row['sites']] * np.asarray(row['mw'])[:,None]
        winners = powers.argmax(axis=0)  # Same tower-order tie break as evaluate().
        signal = powers[winners,np.arange(gains.shape[1])]
        if not np.array_equal(np.round(10*np.log10(np.maximum(signal,1e-30)),2),row['dbm']):
            raise ValueError('Serving power differs from the saved search step')
        serving.append(np.where(signal>0,winners,-1).tolist())
    local = out/'receiver-rays.json'
    if not local.exists() or local.read_bytes() != raw:
        write_atomic(local,raw)
    return {'links_sha256':plan['links_sha256'],'paths':paths,'serving':serving}
