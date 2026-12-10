"""Temporary compatibility for the running gateway's existing per-worker input route."""
import json
import os
import signal
import sys
import time
from pathlib import Path

station = Path(sys.argv[1])
inputs = station/'windows-fleet-20261030'/'demo-inputs'
source = station/'automotive-factory'/'latest-view.json'
path = inputs/'windows-01.json'
backup = inputs/'windows-01.factory-base.json'
ram = Path(os.environ['XDG_RUNTIME_DIR'])/'factory-desktop-input.json'

def swap_bytes(path, payload):
    tmp=path.with_suffix('.factory-part')
    tmp.write_bytes(payload)
    tmp.chmod(0o600)
    tmp.replace(path)

def is_mount():
    return path.is_symlink() and path.readlink()==ram

def run():
    prefix=None
    accepted_layout=None
    while True:
        with source.open('rb') as stream:
            floor=stream.read().strip()
            observed=os.fstat(stream.fileno()).st_mtime
        layout=json.loads(floor).get('layout')
        if prefix is None or not is_mount() or layout!=accepted_layout:
            original=backup.read_bytes() if is_mount() else path.read_bytes()
            value=json.loads(original)
            if not isinstance(value,dict):
                raise ValueError('Windows-01 input must be an object')
            state=json.loads(source.with_name('live-state.json').read_bytes())
            if not layout or state.get('layout')!=layout or not state.get('plan'):
                time.sleep(.25)
                continue
            value.pop('factory_desktop_snapshot',None)
            value['last_accepted_worker_plan']=state['plan']
            base=json.dumps(value,separators=(',',':')).encode()
            swap_bytes(backup,base)
            prefix=base[:-1]+b',"factory_desktop_snapshot":'
            accepted_layout=layout
        if not floor.startswith(b'{') or not floor.endswith(b'}'):
            raise ValueError('Unexpected factory output')
        view=floor[:-1]+b',"desktop_snapshot_at":'+str(observed).encode()+b'}}'
        swap_bytes(ram,prefix+view)
        if not is_mount():
            link=path.with_suffix('.factory-link')
            link.unlink(missing_ok=True)
            link.symlink_to(ram)
            link.replace(path)
        time.sleep(1.2)

def stop(*args):
    raise SystemExit()
signal.signal(signal.SIGTERM,stop)
try:
    run()
finally:
    if is_mount() and backup.is_file():
        swap_bytes(path,backup.read_bytes())
