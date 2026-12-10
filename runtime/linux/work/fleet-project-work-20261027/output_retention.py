"""Bounded publication history. Current work and security evidence are protected.
Called under Catalog.lock; SQLite's writer lock serializes all publication/GC.
"""
import json,time,datetime,re
from pathlib import Path
from output_selection import persistent_workspace_tasks
POLICY={'keep_recent_tasks':3,'max_task_age_days':7,'revision_grace_minutes':30,'worker_published_bytes':1024**3,'catalog_bytes':16*1024**3,'security_workers':['ubuntu-06']}
class PublicationQuotaExceeded(RuntimeError):pass
def initialize(db):
 db.execute('CREATE TABLE IF NOT EXISTS expired_tasks(worker TEXT,task TEXT,expired_at REAL,reason TEXT,PRIMARY KEY(worker,task))');db.commit()
def expired(db,worker,task):return db.execute('select 1 from expired_tasks where worker=? and task=?',(worker,task)).fetchone() is not None
def plan(db,active,now=None):
 now=now or time.time();rows=db.execute('select a.worker,a.task,max(a.mtime_ns)/1e9,sum(a.size) from artifacts a join current_artifacts c on a.id=c.id group by a.worker,a.task order by a.worker,max(a.mtime_ns) desc').fetchall();groups={}
 for w,t,at,size in rows:groups.setdefault(w,[]).append((t,at,size))
 visuals={}
 for w,t,at in db.execute("select a.worker,a.task,max(a.mtime_ns)/1e9 from artifacts a join current_artifacts c on c.id=a.id where a.kind in ('html','image','model3d') and a.size>1600 and a.path not like '%template%' and a.path not like '%installation-check%' group by a.worker,a.task order by max(a.mtime_ns) desc"):
  if w not in visuals and at>now-POLICY['max_task_age_days']*86400:visuals[w]=t
 removals=[]
 for w,tasks in groups.items():
  if w in POLICY['security_workers']:continue
  completed=[t for t,at,size in tasks if t!=active.get(w)]
  protected=set(completed[:POLICY['keep_recent_tasks']])|{active.get(w),visuals.get(w)}
  for t,at,size in tasks:
   if t not in protected:removals.append((w,t,'history-count'))
 return removals

def pin_active_aec_head(db,task):
 # Keep exactly the last complete portfolio while its successor is uploading.
 db.execute('CREATE TEMP TABLE IF NOT EXISTS pinned_aec_assets(id TEXT PRIMARY KEY)')
 db.execute('DELETE FROM pinned_aec_assets')
 if not task or not db.execute("select 1 from sqlite_master where type='table' and name='aec_render_heads'").fetchone():return
 db.execute("""INSERT OR IGNORE INTO pinned_aec_assets
     SELECT file.value FROM aec_render_heads h
     JOIN render_bundles b ON b.id=h.bundle AND b.worker=h.worker AND b.task=h.task
     JOIN tasks t ON t.worker=h.worker AND t.task=h.task
     JOIN json_each(b.manifest) file
     WHERE h.worker='ubuntu-01' AND h.task=? AND h.entry='index.html'
       AND t.title='aec-current' AND length(b.manifest)<=4194304""",(task,))

def maintain(catalog,apply=False,now=None):
 now=now or time.time();db=catalog.db
 try:active={w['id']:w.get('task') for w in json.loads((catalog.fleet/'status.json').read_text()).get('workers',[])}
 except (OSError,ValueError):return {'state':'skipped','reason':'Authoritative active-task state unavailable'}
 active.update({'windows-%02d'%n:'job-000000' for n in range(1,7)})
 try:active.update(persistent_workspace_tasks(json.loads(Path('__DGX_LINUX_HOME__/work/gallery-refine-20261028/vm-publication-state.json').read_text())))
 except (OSError,ValueError):pass
 with catalog.lock,db:
  if not db.in_transaction:db.execute('BEGIN IMMEDIATE')
  # Keep the most recent complete Drug Discovery index with its matching preview.
  from drug_publication import select_for_retention
  study=select_for_retention(catalog)
  removals=[row for row in plan(db,active,now) if not (study and row[:2]==('ubuntu-03',study['task']))]
  out={'at':now,'apply':apply,'expired_tasks':len(removals),'removed_revisions':0,'objects_removed':0,'bytes_reclaimed':0,'policy':POLICY}
  if not apply:return {**out,'tasks':removals}
  for w,t,why in removals:
   db.execute('insert or ignore into expired_tasks values(?,?,?,?)',(w,t,now,why));db.execute('delete from current_artifacts where worker=? and task=?',(w,t));db.execute('delete from artifacts where worker=? and task=?',(w,t));db.execute('delete from tasks where worker=? and task=?',(w,t))
  cutoff=datetime.datetime.fromtimestamp(now-POLICY['revision_grace_minutes']*60,datetime.timezone.utc).isoformat()
  pin_active_aec_head(db,active.get('ubuntu-01'))
  out['removed_revisions']=db.execute('delete from artifacts where worker not in (?) and recorded_at<? and id not in (select id from current_artifacts) and id not in (select id from pinned_aec_assets)',(POLICY['security_workers'][0],cutoff)).rowcount
  if db.execute("select 1 from sqlite_master where type='table' and name='render_bundles'").fetchone():
   valid={r[0] for r in db.execute('select id from artifacts')}
   obsolete=[]
   for ident,worker,raw in db.execute('select id,worker,manifest from render_bundles'):
    if worker in POLICY['security_workers']:continue
    try:
     if not set(json.loads(raw).values()).issubset(valid):obsolete.append((ident,))
    except (ValueError,TypeError):continue
   db.executemany('delete from render_bundles where id=?',obsolete);out['expired_render_bundles']=len(obsolete)
  # Every publisher obtains BEGIN IMMEDIATE before touching objects, so objects
  # cannot disappear between hashing and insertion in another publisher process.
  referenced={r[0] for r in db.execute('select distinct sha256 from artifacts')}
  for p in (catalog.store/'objects').iterdir():
   if p.is_symlink() or not re.fullmatch('[0-9a-f]{64}',p.name) or p.name in referenced:continue
   stat=p.stat()
   if now-stat.st_mtime<1800:continue
   p.unlink();out['objects_removed']+=1;out['bytes_reclaimed']+=stat.st_size
  out['remaining_bytes']=sum(p.stat().st_size for p in (catalog.store/'objects').iterdir() if p.is_file() and not p.is_symlink())
  out['state']='bounded' if out['remaining_bytes']<=POLICY['catalog_bytes'] else 'protected-data-over-budget'
 tmp=catalog.store/'retention-status.pending';tmp.write_text(json.dumps(out,indent=2));tmp.replace(catalog.store/'retention-status.json');return out
