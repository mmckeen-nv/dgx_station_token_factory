"""Read-only acceptance of new, immutable publications on an installed constellation."""
import datetime
import sys
import hashlib
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

def workload_tools():
    import importlib.util
    from pathlib import Path
    base = Path(__file__).resolve().parent
    for runtime in (base / 'runtime', base.parent / 'runtime'):
        script = runtime / 'components/assignments/workloads.py'
        if script.is_file():
            spec = importlib.util.spec_from_file_location('release_workloads', script)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
    raise FileNotFoundError('Missing workload catalog in release')


def expected(platform, selection):
    module = workload_tools()
    rows = module.catalog()
    workers = module.select(platform, selection, rows)
    if platform == 'linux':
        workers.extend(i for i, row in rows.items()
                       if row['platforms'].get('linux', {}).get('owner') in ('guest','dedicated'))
    return workers


def fetch(base,path,limit=8<<20):
    if not path.startswith('/') or path.startswith('//'):
        raise ValueError('Expected same-origin API route')
    with urllib.request.urlopen(base.rstrip('/')+path,timeout=15) as response:
        if urllib.parse.urlsplit(response.url).netloc != urllib.parse.urlsplit(base).netloc:
            raise ValueError('Unexpected cross-origin response')
        data=response.read(limit+1)
        if len(data)>limit:
            raise ValueError('Response exceeds verification bound')
        return data


def snapshot(base, workers, cache=None):
    d = json.loads(fetch(base,'/api/output-status'))
    rows = {}
    for row in d['agents']:
        worker,task = row['id'],row.get('current_task','')
        if worker not in workers or not isinstance(task,str) or not re.fullmatch(r'job-\d{6}',task):
            continue
        if worker=='cfd-01':continue
        marker=(task,row.get('revision'),row.get('last_saved_at'),row.get('file_count'))
        if cache is not None and marker[1] and cache.get(worker,(None,))[0]==marker:
            rows[worker]=cache[worker][1]
            continue
        route='/api/work/'+worker+'/'+task
        data=json.loads(fetch(base,route,64<<20))
        if data.get('agent_id')!=worker or data.get('task_id')!=task:
            raise ValueError('Catalog identity mismatch')
        rows[worker]=[(task,f) for f in data['artifacts'] if f.get('latest') and f['size_bytes']>0
                      and re.fullmatch(r'[a-f0-9]{64}',f.get('sha256',''))
                      and re.fullmatch(r'/api/artifacts/[a-f0-9]{64}',f.get('download_url',''))]
        if cache is not None and marker[1] and rows[worker]:
            cache[worker]=(marker,rows[worker])
    if 'cfd-01' in workers:
        # Linux Airfoil publishes native ParaView output instead of a job catalog.
        rows.pop('cfd-01', None)
        status=json.loads(fetch(base,'/airfoil/status'))
        if status.get('id') != 'cfd-01':
            raise ValueError('Airfoil identity mismatch')
        if status.get('fieldVersion'):
            url='/airfoil/pressure.png'
            data=fetch(base,url,12<<20)
            if not data.startswith(bytes.fromhex('89504e470d0a1a0a')):
                raise ValueError('Expected a ParaView PNG')
            saved=datetime.datetime.fromtimestamp(status['fieldVersion']/1000,datetime.timezone.utc)
            rows['cfd-01']=[('airfoil',dict(path='pressure.png',download_url=url,size_bytes=len(data),
                            saved_at=saved.isoformat(),sha256=hashlib.sha256(data).hexdigest()))]
    return rows


def verify(base, workers, minutes=30):
    # Capture existing content BEFORE waiting; timestamp changes and reimported bytes do not qualify.
    started=time.time()
    deadline=time.monotonic()+60*minutes
    cache={}
    def read_until_ready(remaining):
        last_error=None
        while time.monotonic()<deadline:
            try:
                return snapshot(base,remaining,cache)
            except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
                last_error=exc
                time.sleep(3)
        raise RuntimeError(f'Catalog unavailable during qualification: {last_error}')
    initial=read_until_ready(workers)
    known={w:{f['sha256'] for _,f in initial.get(w,[])} for w in workers}
    pending=set(workers)
    results={}
    while pending and time.monotonic()<deadline:
        time.sleep(5)
        for worker,files in read_until_ready(pending).items():
            for task,f in files:
                try:
                    saved=datetime.datetime.fromisoformat(f['saved_at'].replace('Z','+00:00'))
                except (ValueError, KeyError, AttributeError):
                    continue
                if saved.tzinfo is None or saved.timestamp()<started:
                    continue
                if f['sha256'] in known[worker] or f['size_bytes']>128<<20:
                    continue
                if f['path'].rsplit('/',1)[-1] in ('artifact-manifest.json','plan.json'):
                    continue
                try:
                    body=fetch(base,f['download_url'],128<<20)
                    if len(body)!=f['size_bytes'] or hashlib.sha256(body).hexdigest()!=f['sha256']:
                        continue
                    viewer='/airfoil/' if worker=='cfd-01' else '/result-preview.html?agent='+worker+'&interactive=1'
                    if b'<html' not in fetch(base,viewer).lower():
                        raise ValueError('Project viewer did not return HTML')
                    results[worker]={'task':task,'path':f['path'],'sha256':f['sha256'],'saved_at':f['saved_at'],'url':viewer}
                    pending.remove(worker)
                    print('Verified',worker,task,f['path'],file=sys.stderr,flush=True)
                    break
                except (urllib.error.URLError,TimeoutError,ConnectionError):
                    # Rollover can retire a download between catalog read and fetch.
                    cache.pop(worker,None)
                    break
    if pending:
        raise RuntimeError('No verified new publication for '+', '.join(sorted(pending)))
    return results

if __name__ == '__main__':
    import argparse
    cli=argparse.ArgumentParser()
    cli.add_argument('platform',choices=('windows','linux'))
    cli.add_argument('url')
    cli.add_argument('--sandbox-agents',default='all')
    cli.add_argument('--minutes',type=int,default=90)
    cli.add_argument('--report')
    opts=cli.parse_args()
    # On Windows ubuntu-01 and cfd-01 are verified through their native guest receipts.
    workers=expected(opts.platform,opts.sandbox_agents)
    result=verify(opts.url,workers,opts.minutes)
    if opts.report:
        from commission import write_json
        from pathlib import Path
        write_json(Path(opts.report),result)
    print(json.dumps(result,indent=2))
