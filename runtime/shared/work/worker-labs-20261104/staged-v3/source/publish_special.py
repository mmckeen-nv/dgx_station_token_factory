"""Atomic Spaceflight/native scene snapshot without executing worker code."""
import argparse,json,hashlib,shutil,tempfile,fcntl
from pathlib import Path
from publish_worker import safe,sha

def publish_tree(worker,source,approved,out):
 if worker not in ['ubuntu-02','ubuntu-04']:raise ValueError('Dedicated publisher only')
 source=Path(source).resolve();approved=Path(approved).resolve();out=Path(out).resolve();out.mkdir(parents=True,exist_ok=True)
 record=json.loads((source/'lab-publication.json').read_text()) if (source/'lab-publication.json').exists() else None
 if record and (record.get('worker')!=worker or record.get('complete') is not True or not record.get('run_id')):raise ValueError('Invalid special publication identity')
 allow=json.loads((approved/'trusted-assets.json').read_text());entry='space.html' if worker=='ubuntu-02' else 'index.html'
 # Executable assets must match reviewed bytes; changed worker scripts are never served as trusted code.
 files=[];total=0
 for p in sorted(source.rglob('*')):
  if p.is_symlink():raise ValueError('Symlink')
  if not p.is_file():continue
  rel=str(p.relative_to(source))
  if rel=='lab-publication.json':continue
  total+=p.stat().st_size
  if total>2*1024**3:raise ValueError('Snapshot too large')
  if p.suffix.lower() not in ['.html','.js','.css','.json','.jpg','.png','.jpeg','.webp','.glb','.bin','.license','.md','.txt','.toml','.obj','']:raise ValueError('Unexpected artifact type')
  if p.suffix.lower() in ['.html','.js','.css'] and allow.get(rel)!=sha(p):raise ValueError('Unreviewed executable asset')
  if p.suffix=='.json':json.loads(p.read_text(),parse_constant=lambda s:(_ for _ in ()).throw(ValueError('Nonfinite JSON')))
  files.append((rel,sha(p)))
 if entry not in dict(files):raise ValueError('No lab entry')
 if worker=='ubuntu-02':
  data=json.loads(safe(source,'fleet-data.json').read_text())
  if len(data['missions'])!=30:raise ValueError('Spaceflight fleet must retain 30 missions')
  for m in data['missions']:
   for key in ['model_url','result_url']:
    if key in m:safe(source,m[key])
 if record and dict(files)!={x['path']:x['sha256'] for x in record['sources']}:raise ValueError('Special source manifest mismatch')
 digest=hashlib.sha256(json.dumps({'files':files,'run_id':record.get('run_id') if record else None}).encode()).hexdigest();target=out/(worker+'-'+digest[:20])
 with (out/(worker+'.lock')).open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX)
  if not target.exists():
   tmp=Path(tempfile.mkdtemp(prefix='.special-',dir=out))
   try:
    for rel,h in files:
     dst=tmp/rel;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(safe(source,rel),dst)
     if sha(dst)!=h:raise ValueError('Snapshot changed during copy')
    tmp.rename(target)
   except Exception:shutil.rmtree(tmp);raise
  for rel,h in files:
   if sha(target/rel)!=h:raise ValueError('Existing special publication changed')
  receipt=dict(worker=worker,run_id=record.get('run_id') if record else None,directory=target.name,entry=entry,revision=digest,domain_accepted=False)
  p=out/(worker+'-latest.pending');p.write_text(json.dumps(receipt));p.replace(out/(worker+'-latest.json'));return receipt
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--worker',required=True);p.add_argument('--snapshot',required=True);p.add_argument('--approved-assets',required=True);p.add_argument('--output',required=True);a=p.parse_args();print(json.dumps(publish_tree(a.worker,a.snapshot,a.approved_assets,a.output)))
