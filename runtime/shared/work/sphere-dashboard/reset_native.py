"""Fixed-scope fresh workload reset. Only --execute mutates anything."""
import json,shutil,sqlite3,subprocess,time,fcntl,sys,re
from pathlib import Path
ROOT=Path('__DGX_LINUX_HOME__/work/autonomous-fleet-20261027')
SERVICE='swarm-autonomous-fleet.service'
KEEPER='swarm-native-hermes-uis.service'
def run(*args):return subprocess.run(args,check=True,capture_output=True,text=True,timeout=150).stdout
def remove(p):
    if p.is_symlink() or p.is_file():p.unlink()
    elif p.exists():shutil.rmtree(p)
def validate_worker(root,w):
    if not re.fullmatch(r'(hermes|opencode|openclaw)-(0[1-9]|10)',w['id']):raise RuntimeError('Invalid worker')
    r=root/'workers'/w['id']
    for p in (root/'workers',r,r/'workspace',r/'inputs',r/'reference',r/'state',r/'logs'):
        if p.is_symlink() or not p.is_dir():raise RuntimeError('Unsafe worker directory: '+str(p))
    return r
def purge_worker(root,w):
    r=validate_worker(root,w)
    policy=(r/'workspace'/'AGENTS.md').read_text() if (r/'workspace'/'AGENTS.md').is_file() else None
    for p in (r/'workspace').iterdir():remove(p)
    for p in (r/'logs').iterdir():remove(p)
    for p in (r/'inputs').glob('job-*.json'):remove(p)
    for name in ('prompts','last-check.json'):remove(r/'state'/name)
    if w['runtime']=='hermes':
        home=r/'state/hermes'
        if home.is_symlink():raise RuntimeError('Unsafe Hermes state')
        for name in ('state.db','state.db-wal','state.db-shm','projects.db','projects.db-wal','projects.db-shm','verification_evidence.db','verification_evidence.db-wal','verification_evidence.db-shm','sessions','memories','logs','sandboxes','audio_cache','image_cache','cron'):
            remove(home/name)
    elif w['runtime']=='opencode':
        for name in ('oc-data','oc-cache'):remove(r/'state'/name)
    else:remove(r/'state/claw')
    # Restore only the original immutable starter sources for coding workers.
    if w['runtime']=='opencode':
        for p in (r/'reference').rglob('*'):
            if p.is_symlink():raise RuntimeError('Reference must not contain symlinks')
        shutil.copytree(r/'reference',r/'workspace',dirs_exist_ok=True)
    for name in ('inputs','reference'):(r/'workspace'/name).mkdir(exist_ok=True)
    if policy is not None:(r/'workspace'/'AGENTS.md').write_text(policy)
def active_roster(root):
    roster=json.loads((root/'roster.json').read_text())['workers']
    expected={f'{runtime}-{i:02d}' for runtime,ids in [('hermes',range(7,11)),('opencode',range(1,8)),('openclaw',range(1,8))] for i in ids}
    ids=[w['id'] for w in roster]
    retired=set(json.loads((root/'retired-workers.json').read_text())['retired_ids'])
    if len(ids)!=18 or set(ids)!=expected or set(ids)&retired:
        raise RuntimeError('Expected 18 active native workers (4 Hermes, 7 OpenCode, 7 OpenClaw), excluding retired VM replacements')
    return roster

def main():
    roster=active_roster(ROOT)
    for w in roster:
        validate_worker(ROOT,w)
        if w['runtime']!=w['id'].rsplit('-',1)[0]:raise RuntimeError('Runtime mismatch')
        info=json.loads(run('docker','inspect',w['container']))[0]
        if info['Config']['Labels'].get('swarm.autonomous.owner')!=ROOT.name:raise RuntimeError('Container ownership mismatch')
    if '--execute' not in sys.argv:
        print(json.dumps({'workers':len(roster),'operatorStopped':(ROOT/'STOP').exists(),'mode':'validation-only'}));return
    lock=(ROOT/'fresh-start.lock').open('w');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    if (ROOT/'STOP').exists():raise RuntimeError('Operator STOP is active; fresh start was not performed')
    status=json.loads((ROOT/'status.json').read_text())
    if not status.get('drain_supported'):raise RuntimeError('Supervisor must load drain support before a fresh start')
    drain=ROOT/'DRAIN';drain.touch(exist_ok=False);drain_at=time.time();stopped=False
    try:
        deadline=time.monotonic()+660
        while True:
            s=json.loads((ROOT/'status.json').read_text())
            from datetime import datetime,timezone
            age=(datetime.now(timezone.utc)-datetime.fromisoformat(s['updated_at'].replace('Z','+00:00'))).total_seconds()
            if age>20:raise RuntimeError('Cannot verify inference drain: stale supervisor status')
            if datetime.fromisoformat(s['updated_at'].replace('Z','+00:00')).timestamp()>=drain_at and not s['active_model_requests'] and not any(w.get('requests',0) for w in s['workers']):break
            if time.monotonic()>deadline:raise RuntimeError('Inference drain timed out; nothing purged')
            time.sleep(2)
        if (ROOT/'STOP').exists():raise RuntimeError('Operator stopped fleet during drain; nothing purged')
        run('systemctl','--user','stop',KEEPER)
        run('systemctl','--user','stop',SERVICE);stopped=True
        for w in roster:
            info=json.loads(run('docker','inspect',w['container']))[0]
            if info['State']['Running']:raise RuntimeError('Worker still running; refusing purge')
        for w in roster:purge_worker(ROOT,w)
        with sqlite3.connect(ROOT/'state.sqlite') as db:db.execute('delete from workers')
        drain.unlink()
        run('systemctl','--user','start',SERVICE)
        run('systemctl','--user','is-active','--quiet',SERVICE)
        run('systemctl','--user','start',KEEPER)
        print('Fresh workloads started. Old work and sessions purged; original containers and runtime configuration retained.')
    finally:
        if not stopped:drain.unlink(missing_ok=True)
if __name__=='__main__':main()
