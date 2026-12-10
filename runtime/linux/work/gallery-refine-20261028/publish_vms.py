"""Publish immutable VM artifacts into the existing catalog without touching agent turns."""
import zlib
import aec_revision_retention
import spaceflight_publication as space
import sqlite3
import concurrent.futures,fcntl,importlib.util,io,json,os,re,subprocess,sys,tarfile,tempfile,time
from pathlib import Path
root=Path(__file__).parent;statefile=root/'vm-publication-state.json';lock=open(root/'publication.lock','a+');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
sys.path.insert(0,str(root.parent/'fleet-project-work-20261027'))
spec=importlib.util.spec_from_file_location('artifact_service','__DGX_LINUX_HOME__/work/fleet-project-work-20261027/artifact_service.py');mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
mod.ALLOWED.update({'.jsonl','.fcstd','.glb','.gltf','.ply'})
catalog=mod.Catalog('__DGX_LINUX_HOME__/work/autonomous-fleet-20261027','__DGX_LINUX_HOME__/work/fleet-project-work-20261027/published');catalog.db.execute('pragma busy_timeout=1000')
state=json.loads(statefile.read_text()) if statefile.exists() else {'seen':{},'tasks':{}};status={'at':time.time(),'workers':{},'errors':{}};state.setdefault('last_success',{})
space_seen=space.reconcile(catalog,state['tasks'].get('02',{}),state['seen'].get('02',{}))
if '02' in state['seen']:state['seen']['02']=space_seen
# Only suppress a current AEC upload when the catalog still has its pointer
# and object. Older revisions are excluded by the guest's manifest traversal.
aec_task=state['tasks'].get('01',{}).get('aec-current')
if aec_task and '01' in state['seen']:
 aec_files={}
 for path,size,mtime,sha in catalog.db.execute('select c.path,a.size,a.mtime_ns,a.sha256 from current_artifacts c join artifacts a on a.id=c.id where c.worker=? and c.task=?',('ubuntu-01',aec_task)):
  try:
   if (catalog.store/'objects'/sha).stat().st_size==size:aec_files['aec-current/'+path]=[size,mtime]
  except FileNotFoundError:pass
 state['seen']['01']={k:fp for k,fp in state['seen']['01'].items() if not k.startswith('aec-current/') or aec_files.get(k)==fp}

if os.statvfs(catalog.store).f_bavail*os.statvfs(catalog.store).f_frsize<20*1024**3:raise RuntimeError('Low publication disk space')
def bounded_write(catalog,operation):
 """One file or metadata batch per transaction; never wrap guest/network IO."""
 for attempt in range(2):
  try:
   with catalog.lock:
    if catalog.db.in_transaction:
     catalog.db.rollback()
     raise RuntimeError('Unexpected open publication transaction')
    with catalog.db:
     return operation()
  except sqlite3.OperationalError as exc:
   if catalog.db.in_transaction:catalog.db.rollback()
   if attempt or not any(x in str(exc).lower() for x in ('locked','busy')):raise
   time.sleep(.1)
  finally:
   # The connection must be idle before waiting for another archive or worker.
   if catalog.db.in_transaction:catalog.db.rollback()

# Retire only historical AEC live-index pointers before importing new work.
# Immutable history, existing render bundles, and guest CAD sources are untouched.
if state['tasks'].get('01',{}).get('aec-current'):
 def prune_aec():
  catalog.db.execute('BEGIN IMMEDIATE')
  return aec_revision_retention.prune(catalog,state['tasks']['01']['aec-current'],root/'aec-pointer-backups')
 status['aec_retention']=bounded_write(catalog,prune_aec)

def collect(remote):
 cmd=['python3',str(root/'export_host.py'),'--local-inventory'] if not remote else ['ssh','-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','StrictHostKeyChecking=yes','-o','UserKnownHostsFile='+str(root/'station2-known-hosts'),'-o','ConnectTimeout=10','-i',str(root/'vm-evidence-readonly'),'__DGX_CORE_USER_AT____DGX_PEER_HOST__','export']
 guests=('04','05','06') if remote else ('01','02','03')
 inventory={guest:state['seen'].get(guest,{}) for guest in guests}
 payload=json.dumps(inventory,separators=(',',':')).encode()
 if remote and len(payload)>1024*1024:payload=b'ZINV1\n'+zlib.compress(payload,3)
 f=tempfile.TemporaryFile();p=subprocess.run(cmd,input=payload,stdout=f,stderr=subprocess.PIPE,timeout=130)
 if p.returncode:f.close();raise RuntimeError('Station export unavailable')
 f.seek(0);return f
with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
 futures={pool.submit(collect,remote):remote for remote in [False,True]}
 for future in concurrent.futures.as_completed(futures):
  try:archivefile=future.result()
  except Exception as e:status['errors']['station2' if futures[future] else 'station1']=str(e);continue
  if catalog.db.in_transaction:
   catalog.db.rollback();raise RuntimeError('Publication transaction escaped file boundary')
  with archivefile,tarfile.open(fileobj=archivefile) as outer:
   for entry in outer:
    if entry.name=='host.json':status['errors'].update(json.load(outer.extractfile(entry)).get('errors',{}));continue
    if not re.fullmatch(r'0[1-6]\.tar',entry.name) or entry.size>(208 if entry.name=='02.tar' else 180)*1024**2:continue
    ident=entry.name[:2];worker='ubuntu-'+ident;cache=dict(state['seen'].get(ident,{}));mapping=dict(state['tasks'].get(ident,{}));count=0
    try:
     with tarfile.open(fileobj=outer.extractfile(entry)) as inner,tempfile.TemporaryDirectory(dir=root) as tmp:
      manifest=json.load(inner.extractfile('manifest.json'));records={x['path']:x['fingerprint'] for x in manifest['records']};groups={};space_pending=[];pending_files=[]
      def flush_files():
       if not pending_files:return 0
       def publish_batch():
        # Bound lock duration and count each worker's quota once per transaction.
        catalog.db.execute('BEGIN IMMEDIATE')
        quota_usage={}
        for rel,fp,base,dest,short,target_task in pending_files:
         catalog.publish(worker,target_task,base,dest,quota_usage=quota_usage)
         if dest.suffix.lower() in {'.fcstd','.glb','.gltf','.ply'}:catalog.db.execute('update artifacts set kind=? where worker=? and task=? and path=?',('model3d',worker,target_task,str(short)))
         if dest.suffix.lower()=='.jsonl':catalog.db.execute('update artifacts set kind=? where worker=? and task=? and path=?',('data',worker,target_task,str(short)))
       bounded_write(catalog,publish_batch)
       for rel,fp,base,dest,short,target_task in pending_files:
        cache[str(rel)]=fp;group=rel.parts[0] if len(rel.parts)>1 else '_overview';groups[group]=max(groups.get(group,0),fp[1]/1e9)
       total=len(pending_files);pending_files.clear();return total
      for item in inner:
       if not item.name.startswith('files/') or not item.isfile() or item.size>128*1024**2:continue
       rel=Path(item.name[6:])
       if rel.is_absolute() or '..' in rel.parts or str(rel) not in records:continue
       group=rel.parts[0] if len(rel.parts)>1 else '_overview';short=Path(*rel.parts[1:]) if len(rel.parts)>1 else rel
       if group not in mapping:mapping[group]='job-'+str(len(mapping)+1).zfill(6)
       task=mapping[group];base=Path(tmp)/group;dest=base/short;dest.parent.mkdir(parents=True,exist_ok=True)
       with inner.extractfile(item) as source,dest.open('wb') as target:
        import shutil;shutil.copyfileobj(source,target)
       fp=records[str(rel)];os.utime(dest,ns=(fp[1],fp[1]))
       if worker==space.WORKER and group==space.GROUP:
        space_pending.append((str(rel),fp,base,dest))
        continue
       pending_files.append((rel,fp,base,dest,short,task))
       if len(pending_files)>=32:count+=flush_files()
      count+=flush_files()
      if worker==space.WORKER and space.GROUP in mapping:
       task=mapping[space.GROUP]
       def publish_space():
        # Validate immutable bytes without blocking unrelated viewer/catalog writes.
        current=space.catalog_files(catalog,task)
        candidate={path: record[2] for path,record in current.items()}
        candidate.update({dest.relative_to(base).as_posix():dest for _,_,base,dest in space_pending})
        space.validate(candidate)
        # Retention or another publisher may have changed pointers during validation.
        # Recheck under the write lock before switching all live pointers together.
        catalog.db.execute('BEGIN IMMEDIATE')
        if space.catalog_files(catalog,task)!=current:
         raise ValueError('Spaceflight catalog changed during validation; retaining prior publication')
        quota_usage={}
        for _,fp,base,dest in space_pending:
         path=dest.relative_to(base).as_posix()
         old=current.get(path)
         if old and (not old[2].is_file() or old[2].stat().st_size!=old[0]):
          catalog.db.execute('delete from current_artifacts where worker=? and task=? and path=?',(worker,task,path))
          quota_usage.pop(worker,None)
          # Only the content-addressed object for identical, freshly exported bytes can be replaced.
          import hashlib
          with dest.open('rb') as stream:digest=hashlib.file_digest(stream,'sha256').hexdigest()
          if old[2].name==digest:old[2].unlink(missing_ok=True)
         catalog.publish(worker,task,base,dest,quota_usage=quota_usage)
         committed=catalog.db.execute('select a.size,a.mtime_ns from current_artifacts c join artifacts a on a.id=c.id where c.worker=? and c.task=? and c.path=?',(worker,task,path)).fetchone()
         if committed!=tuple(fp):raise ValueError('Spaceflight asset was not indexed: '+path)
       if space_pending or not space_seen:
        bounded_write(catalog,publish_space)
       for rel,fp,_,_ in space_pending:
        cache[rel]=fp;groups[space.GROUP]=max(groups.get(space.GROUP,0),fp[1]/1e9);count+=1
      def publish_task_metadata():
       for group,mtime in groups.items():
        if worker=='ubuntu-03':
         from drug_publication import add_study_preview
         add_study_preview(catalog,mapping[group])
        title='Workstation overview' if group=='_overview' else group
        catalog.db.execute('insert or replace into tasks values(?,?,?,?,?,?)',(worker,mapping[group],title,'Saved from Ubuntu '+ident+' / workloads/evidence/'+group+'. Agent-produced evidence; not independently validated.','in_progress',__import__('datetime').datetime.fromtimestamp(mtime,__import__('datetime').timezone.utc).isoformat()))
      bounded_write(catalog,publish_task_metadata)
      status['workers'][worker]={'new_or_updated_files':count,'known_files':len(cache),'deferred':len(manifest.get('deferred',[]))}
      state['seen'][ident]=cache;state['tasks'][ident]=mapping;state['last_success'][worker]=time.time()
    except (ValueError,OSError) as e:
     status['errors'][worker]=('Spaceflight publication held: '+str(e)[:240]) if worker==space.WORKER else 'Guest publication failed: '+type(e).__name__
    except Exception as e:status['errors'][worker]='Guest publication failed: '+type(e).__name__
if catalog.db.in_transaction:catalog.db.rollback();raise RuntimeError('Publication transaction escaped worker boundary')
status['finished_at']=time.time();state['last_run']=status;temp=statefile.with_suffix('.tmp');temp.write_text(json.dumps(state));temp.replace(statefile);print(json.dumps(status))
if status['errors']:sys.exit(1)
