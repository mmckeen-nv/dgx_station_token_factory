"""Atomic trusted-renderer publication from data. Never executes a worker's code."""
import argparse,json,hashlib,shutil,tempfile,math,os,fcntl,datetime,base64
from pathlib import Path
R=Path(__file__).resolve().parents[1]
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def bindings():return {r['worker']:r for r in json.loads((R/'bindings.json').read_text())['workers']}
def safe(root,name):
 p=Path(name)
 if p.is_absolute() or not p.parts or '..' in p.parts:raise ValueError('Unsafe relative artifact path')
 f=root/p
 if any((root/Path(*p.parts[:i])).is_symlink() for i in range(1,len(p.parts)+1)) or not f.is_file() or not f.resolve().is_relative_to(root.resolve()):raise ValueError('Missing/unsafe source')
 return f

def check(result,worker):
 b=bindings()
 if worker not in b:raise ValueError('Excluded or unknown worker')
 if result.get('worker')!=worker:raise ValueError('Worker identity mismatch')
 if not result.get('run_id') or len(str(result['run_id']))>120:raise ValueError('Run identity required')
 expected=b[worker]['kind']
 if result.get('kind')!=expected:raise ValueError('Result does not match assigned renderer')
 if result.get('complete') is not True:raise ValueError('Publication is incomplete')
 d=result.get('data');json.dumps(d,allow_nan=False)
 if not isinstance(d,dict) or not d:raise ValueError('No result data')
 if expected=='radio':
  if not d.get('scenarios') or len(d['scenarios'])>24:raise ValueError('Invalid radio experiments')
  for s in d['scenarios']:
   if not s.get('samples') or not s.get('route'):raise ValueError('Missing radio fields')
   if not 0<=s['coverage_percent']<=100:raise ValueError('Invalid coverage')
   expected_cov=100*sum(p['sinr_db']>=0 for p in s['samples'])/len(s['samples'])
   if abs(expected_cov-s['coverage_percent'])>1e-6:raise ValueError('Coverage summary mismatch')
   for p in s['samples']+s['route']:
    if p['distance_m']<=0 or p['upper_bound_mbps']<0 or not 0<=p['site']<s['sites']:raise ValueError('Invalid link record')
 if expected=='logistics':
  for p in d['policies']:
   count=len(p['orders']);prior=0
   for f in p['frames']:
    if f['released']!=f['delivered']+f['in_transit']+f['waiting'] or not prior<=f['delivered']<=count:raise ValueError('Cargo conservation failure')
    prior=f['delivered']
   if p['delivered']!=p['frames'][-1]['delivered']:raise ValueError('Final delivery mismatch')
 if expected in ['manufacturing','aec']:
  import sys
  sys.path.insert(0,str(R/'adapters/aec'));from publish_scene import validate
  validate({'projects':d['projects']})
 if expected=='earth':
  g=d['grid']
  if not g or len(g)>1000 or not all(len(x)==len(g[0]) for x in g):raise ValueError('Invalid elevation grid')
 return b[worker]
def publish(worker,root,out):
 root=Path(root).resolve();out=Path(out).resolve();p=safe(root,'lab-result.json')
 if p.stat().st_size>64*1024**2:raise ValueError('Result too large')
 result=json.loads(p.read_text());b=check(result,worker)
 if b['publisher'] in ['spaceflight','native-isaac']:raise ValueError('Use the dedicated multi-asset/native adapter')
 files=[];total=0
 for a in result.get('sources',[]):
  f=safe(root,a['path']);total+=f.stat().st_size
  if total>512*1024**2 or sha(f)!=a['sha256']:raise ValueError('Source hash/size failure')
  files.append({'path':a['path'],'sha256':a['sha256'],'size':f.stat().st_size,'included':True})
 if not files:raise ValueError('Reproducible source evidence required')
 d={'worker':worker,'title':b['title'],'task':str(result['run_id']),'kind':result['kind'],'data':result['data'],'mode':'Published worker result','updated':result.get('observed_at','Source timestamp not supplied'),'validation':'Host publication checks passed; domain acceptance not implied','limitations':result.get('limitations',[]),'notes':{'Agent milestone claim':json.dumps(result.get('milestone',{}))},'files':files}
 campaign_file=R/'campaigns'/f'{worker}.json'
 if campaign_file.exists():d['campaigns']=json.loads(campaign_file.read_text())['projects']
 if result['kind']=='logistics':d['data']['earth_texture']='data:image/jpeg;base64,'+base64.b64encode((R/'assets/earth.jpg').read_bytes()).decode()
 body=(R/'renderer/template.html').read_text().replace('/*DATA*/',json.dumps(d,allow_nan=False,separators=(',',':')).replace('<','\\u003c'))
 body=body.replace('STAGED / SAVED RESULTS','PUBLISHED WORKER RESULT')
 digest=hashlib.sha256(body.encode()).hexdigest();out.mkdir(parents=True,exist_ok=True)
 with (out/(worker+'.lock')).open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX);target=out/(worker+'-'+digest[:20])
  if not target.exists():
   tmp=Path(tempfile.mkdtemp(prefix='.lab-',dir=out))
   try:
    (tmp/'index.html').write_text(body)
    for a in files:
     q=tmp/'evidence'/worker/a['path'];q.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(safe(root,a['path']),q)
     if sha(q)!=a['sha256']:raise ValueError('Artifact changed during publication')
    (tmp/'receipt.json').write_text(json.dumps({'worker':worker,'run_id':result['run_id'],'page_sha256':digest,'domain_accepted':False,'source_files':files}));tmp.rename(target)
   except Exception:shutil.rmtree(tmp);raise
  if sha(target/'index.html')!=digest:raise ValueError('Published page changed')
  for a in files:
   if sha(target/'evidence'/worker/a['path'])!=a['sha256']:raise ValueError('Published source changed')
  receipt=dict(worker=worker,run_id=result['run_id'],directory=target.name,page_sha256=digest,published_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),domain_accepted=False)
  pending=out/(worker+'-latest.pending');pending.write_text(json.dumps(receipt));pending.replace(out/(worker+'-latest.json'))
 return receipt
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--worker',required=True);p.add_argument('--snapshot',required=True);p.add_argument('--output',required=True);a=p.parse_args();print(json.dumps(publish(a.worker,a.snapshot,a.output)))
