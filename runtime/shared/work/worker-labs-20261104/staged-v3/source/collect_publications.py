"""Host-side one-pass publication adapter. Reads allowlisted artifact objects only.
Install as a single timer after activation; never starts an agent or changes acceptance.
"""
import argparse,json,sqlite3,tempfile,shutil,hashlib,datetime,fcntl
from pathlib import Path
from publish_worker import publish,bindings,sha

def collect(store,out):
 store=Path(store).resolve();out=Path(out).resolve();out.mkdir(parents=True,exist_ok=True);observations=[]
 with (out/'collector.lock').open('a') as lock:
  try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  except BlockingIOError:return {'state':'already-running'}
  db=sqlite3.connect('file:'+str(store/'catalog.sqlite')+'?mode=ro',uri=True)
  for worker,b in bindings().items():
   special=b['publisher'] in ['spaceflight','native-isaac']
   marker='lab-publication.json' if special else 'lab-result.json'
   # Newest complete typed publication; never reinterpret an old session as the current run.
   rows=db.execute("select a.task,a.sha256 from artifacts a join current_artifacts c on c.id=a.id where c.worker=? and c.path=? order by a.recorded_at desc limit 1",(worker,marker)).fetchall()
   if not rows:observations.append({'worker':worker,'state':'awaiting-worker-result'});continue
   task,digest=rows[0];tmp=Path(tempfile.mkdtemp(prefix='.intake-',dir=out))
   try:
    src=store/'objects'/digest
    if src.is_symlink() or sha(src)!=digest:raise ValueError('Bad catalog object')
    if src.stat().st_size>64*1024**2:raise ValueError('Result exceeds size cap')
    shutil.copy2(src,tmp/marker);data=json.loads(src.read_text())
    if data.get('worker')!=worker or data.get('complete') is not True:raise ValueError('Invalid publication identity or incomplete result')
    if data.get('run_id')!=task:raise ValueError('Result run does not match catalog task')
    for a in data.get('sources',[]):
     rel=Path(a['path'])
     if rel.is_absolute() or '..' in rel.parts:raise ValueError('Unsafe source path')
     row=db.execute('select a.sha256,a.size from artifacts a join current_artifacts c on c.id=a.id where c.worker=? and c.task=? and c.path=?',(worker,task,str(rel))).fetchone()
     if not row or row[0]!=a['sha256'] or row[1]>128*1024**2:raise ValueError('Source publication pending or mismatched')
     s=store/'objects'/row[0]
     if s.is_symlink() or sha(s)!=row[0]:raise ValueError('Bad source object')
     dest=tmp/rel;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(s,dest)
    if special:
     from publish_special import publish_tree
     approved=Path(__file__).resolve().parents[1]/'approved'/worker
     if not (approved/'trusted-assets.json').exists():raise ValueError('Native viewer executable asset review is pending')
     receipt=publish_tree(worker,tmp,approved,out)
    else:receipt=publish(worker,tmp,out)
    observations.append({'state':'published',**receipt})
   except (OSError,ValueError,KeyError,TypeError) as e:observations.append({'worker':worker,'state':'retaining-last-good','reason':str(e)[:180]})
   finally:shutil.rmtree(tmp)
  status={'observed_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'workers':observations,'security_touched':False};tmp=out/'collector-status.pending';tmp.write_text(json.dumps(status));tmp.replace(out/'collector-status.json');return status
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--store',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();print(json.dumps(collect(a.store,a.output)))
