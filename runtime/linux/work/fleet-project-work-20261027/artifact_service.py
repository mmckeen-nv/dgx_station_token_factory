"""Versioned publication of agent deliverables; never serves state or arbitrary workspace paths."""
import tempfile,zipfile
import publication_bundle
import field_baseline
import guest_publication
import radio_render_bundle
import flight_visuals
import output_retention
import manufacturing_mesh_history
import materialize_mesh_downloads
import result_readers
import worker_workbenches
import basic_tables
import direct_publication
import drug_publication
import sandbox_studio
from output_selection import select_output,declared_entrypoint,persistent_workspace_tasks,bind_owned_manifest,presentation_revision
from visual_quality import image_check
from functools import lru_cache
@lru_cache(maxsize=4096)
def usable_thumbnail(path):
 try:image_check(path,640,360);return True
 except (ValueError,OSError):return False
import argparse,datetime,hashlib,http.server,json,mimetypes,os,pathlib,re,sqlite3,threading,time,urllib.parse,shutil
ALLOWED={'.cpp','.md','.txt','.json','.csv','.tsv','.py','.js','.ts','.tsx','.jsx','.css','.html','.scad','.stl','.obj','.mtl','.png','.jpg','.jpeg','.webp','.pdf','.toml','.yaml','.yml','.svg','.step','.stp','.fcstd','.jsonl','.glb','.gltf','.ply','.mjs','.bin','.woff2'}
SKIP={'node_modules','.git','.venv','__pycache__','inputs','reference','state','logs'}
def utc():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def kind(path):
 ext=pathlib.Path(path).suffix.lower()
 return 'model3d' if ext in ('.stl','.obj','.step','.stp','.fcstd','.glb','.gltf','.ply') else 'image' if ext in ('.png','.jpg','.jpeg','.webp','.svg') else 'html' if ext=='.html' else 'pdf' if ext=='.pdf' else 'report' if ext in ('.md','.txt') else 'data' if ext in ('.json','.jsonl','.csv','.tsv') else 'source'
def scoped_manifest(manifest,worker,task,workspace):
 # Canonicalize only the exact path for this job. Keep identity checks and
 # declared_entrypoint's traversal and file type validation in place.
 if not isinstance(manifest,dict):return manifest
 m=dict(manifest)
 if isinstance(m.get('entrypoint'),str):
  m['entrypoint']=m['entrypoint'].removeprefix('/workspace/deliverables/'+task+'/')
 # Legacy Ubuntu export identifies the runtime instead of the VM. Accept
 # the alias only for this supervisor-owned molecular workspace pointer.
 if (worker=='ubuntu-03' and workspace==task and m.get('worker')=='hermes-agent'
     and 'task' not in m and m.get('entrypoint')=='index.html'
     and str(m.get('mission','')).startswith('Molecular Research')):
  m['worker']=worker
 return m

class Catalog:
 def __init__(self,fleet,store):
  self.fleet=pathlib.Path(fleet);self.store=pathlib.Path(store);(self.store/'objects').mkdir(parents=True,exist_ok=True);self.lock=threading.RLock()
  self.db=sqlite3.connect(self.store/'catalog.sqlite',check_same_thread=False);self.db.execute('pragma journal_mode=WAL');self.db.execute('pragma busy_timeout=20000')
  self.db.executescript('''CREATE TABLE IF NOT EXISTS artifacts(id TEXT PRIMARY KEY,worker TEXT,task TEXT,path TEXT,sha256 TEXT,size INTEGER,mtime_ns INTEGER,kind TEXT,recorded_at TEXT);
CREATE INDEX IF NOT EXISTS by_task ON artifacts(worker,task,path,mtime_ns);
CREATE TABLE IF NOT EXISTS current_artifacts(worker TEXT,task TEXT,path TEXT,id TEXT,PRIMARY KEY(worker,task,path));
CREATE TABLE IF NOT EXISTS tasks(worker TEXT,task TEXT,title TEXT,summary TEXT,status TEXT,updated_at TEXT,PRIMARY KEY(worker,task));''');self.db.commit()
  output_retention.initialize(self.db)
  materialize_mesh_downloads.initialize(self.db)
  self.updated_at=None;self.error=None;self.worker_errors={};self.skipped=0
 def publish(self,worker,task,root,file,quota_usage=None):
  # Optional usage cache belongs to one caller-owned write transaction only.
  if output_retention.expired(self.db,worker,task):return
  rel=file.relative_to(root)
  if (file.suffix.lower() not in ALLOWED and not (worker=="openclaw-06" and file.suffix.lower()==".dxf")) or any(p.startswith('.') or p in SKIP for p in rel.parts):return
  if file.is_symlink() or any(p.is_symlink() for p in file.parents if p!=root.parent and root in [p,*p.parents]):return
  st=file.stat()
  if not file.is_file() or st.st_size>128*1024**2:self.skipped+=1;return
  old=self.db.execute('select a.size,a.mtime_ns from artifacts a join current_artifacts c on c.id=a.id where c.worker=? and c.task=? and c.path=?',(worker,task,str(rel))).fetchone()
  if old==(st.st_size,st.st_mtime_ns):return
  if not self.db.in_transaction:self.db.execute("BEGIN IMMEDIATE")
  if worker not in output_retention.POLICY['security_workers']:
   if quota_usage is None or worker not in quota_usage:
    used=self.db.execute('select coalesce(sum(a.size),0) from artifacts a join current_artifacts c on c.id=a.id where c.worker=?',(worker,)).fetchone()[0]
    if quota_usage is not None:quota_usage[worker]=used
   else:used=quota_usage[worker]
   if used-(old[0] if old else 0)+st.st_size>output_retention.POLICY['worker_published_bytes']:
    raise output_retention.PublicationQuotaExceeded('Published output budget reached for '+worker+'; keep current source, replace redundant output snapshots')
  h=hashlib.sha256();tmp=self.store/'objects'/('pending-'+hashlib.sha256((worker+task+str(rel)).encode()).hexdigest())
  with file.open('rb') as source,tmp.open('wb') as target:
   while chunk:=source.read(1024*1024):h.update(chunk);target.write(chunk)
  after=file.stat()
  if st.st_size!=after.st_size or st.st_mtime_ns!=after.st_mtime_ns:tmp.unlink();return
  sha=h.hexdigest();obj=self.store/'objects'/sha
  if obj.exists():tmp.unlink()
  else:tmp.replace(obj)
  identity=hashlib.sha256((worker+'\0'+task+'\0'+str(rel)+'\0'+sha).encode()).hexdigest()
  self.db.execute('insert into artifacts values(?,?,?,?,?,?,?,?,?) on conflict(id) do update set mtime_ns=excluded.mtime_ns',(identity,worker,task,str(rel),sha,st.st_size,st.st_mtime_ns,kind(str(rel)),utc()))
  self.db.execute('insert or replace into current_artifacts values(?,?,?,?)',(worker,task,str(rel),identity))
  if quota_usage is not None and worker not in output_retention.POLICY['security_workers']:
   quota_usage[worker]=used-(old[0] if old else 0)+st.st_size
  return True
 def scan(self):
  scan_worker_errors={}
  self.error=None
  disk=os.statvfs(self.store)
  if disk.f_bavail*disk.f_frsize<20*1024**3:raise RuntimeError('Artifact publication paused: less than 20 GiB free')
  from catalog_snapshot import AcceptedTasks
  if not hasattr(self,'accepted_tasks'):self.accepted_tasks=AcceptedTasks()
  accepted=self.accepted_tasks.read(self.fleet/'events.jsonl')
  roster=json.loads((self.fleet/'roster.json').read_text());roster=roster if isinstance(roster,list) else roster['workers']
  windows_root=pathlib.Path('__DGX_LINUX_HOME__/work/windows-fleet-20261030')
  try:roster += [{**w,'title':w['name'],'windows':True} for w in json.loads((windows_root/'roles.json').read_text())]
  except (OSError,ValueError):pass
  for w in roster:
   base=(windows_root if w.get('windows') else self.fleet)/'workers'/w['id']/'workspace/deliverables'
   if not base.exists() or base.is_symlink():continue
   for root in sorted(base.iterdir()):
    if not re.fullmatch(r'job-\d{6}',root.name) or root.is_symlink() or not root.is_dir():continue
    if output_retention.expired(self.db,w['id'],root.name):continue
    title=w.get('title',w['id']);summary='';manifest=root/'artifact-manifest.json'
    if manifest.is_file() and not manifest.is_symlink() and manifest.stat().st_size<1024*1024:
     try:
      m=json.loads(manifest.read_text());title=str(m.get('title') or title)[:300];summary=str(m.get('summary') or '')[:3000]
     except (ValueError,OSError):pass
    with self.lock,self.db:
     self.db.execute('BEGIN IMMEDIATE')
     self.db.execute('insert or replace into tasks values(?,?,?,?,?,?)',(w['id'],root.name,title,summary,'verified' if (w['id'],root.name) in accepted else 'in_progress',utc()))
    if root.name=='job-000000' and w['id'] in ('windows-01','windows-06'):
     # Persistent guest folders also contain many gigabytes of older studies.
     # Index the same manifest as the viewer. Leave the workspaces untouched.
     run,active_files=guest_publication.evidence(w['id'],root)
     if run and active_files:
      with self.lock,self.db:
       self.db.execute('BEGIN IMMEDIATE')
       worker=w['id']
       prior={x[0] for x in self.db.execute('SELECT path FROM current_artifacts WHERE worker=? AND task=?',(worker,root.name))}
       self.db.executemany('DELETE FROM current_artifacts WHERE worker=? AND task=? AND path=?',
                           ((worker,root.name,name) for name in prior-active_files.keys()))
       usage={}
       for name in sorted(active_files,key=lambda n:active_files[n][1],reverse=True):
        try:self.publish(worker,root.name,root,root/name,usage)
        except (FileNotFoundError,PermissionError):continue
        except output_retention.PublicationQuotaExceeded as exc:scan_worker_errors[worker]=str(exc)
     continue
    retired=manufacturing_mesh_history.superseded_mesh_paths(w['id'],root.name,root)
    if retired:
     with self.lock,self.db:manufacturing_mesh_history.unindex_superseded(self.db,w['id'],root.name,retired)
    n=0
    for parent,dirs,files in os.walk(root,followlinks=False):
     dirs[:]=[d for d in dirs if not d.startswith('.') and d not in SKIP and not (pathlib.Path(parent)/d).is_symlink()]
     for name in files:
      if retired and (pathlib.Path(parent)/name).relative_to(root).as_posix() in retired:continue
      if n>=500:break
      try:
       with self.lock,self.db:
        if materialize_mesh_downloads.skip_retired(self,w['id'],root.name,(pathlib.Path(parent)/name).relative_to(root).as_posix()):continue
        if self.publish(w['id'],root.name,root,pathlib.Path(parent)/name):n+=1
      except (FileNotFoundError,PermissionError):continue
      except output_retention.PublicationQuotaExceeded as e:self.skipped+=1;scan_worker_errors[w["id"]]=str(e);continue
     if n>=500:self.skipped+=1;break
  try:materialize_mesh_downloads.maintain(self)
  except Exception as e:scan_worker_errors['windows-05']='Original CAD downloads waiting: '+type(e).__name__+': '+str(e)
  self.worker_errors=scan_worker_errors
  self.updated_at=utc()
 def artifacts(self,w,t):
  rows=self.db.execute('select id,path,sha256,size,kind,recorded_at from artifacts where worker=? and task=? order by recorded_at desc,id',(w,t)).fetchall();current={x[0] for x in self.db.execute('select id from current_artifacts where worker=? and task=?',(w,t))};out=[]
  guest_files=guest_publication.evidence(w)[1] if re.fullmatch(r'windows-0[1-6]',w) else None
  for id,path,sha,size,k,at in rows:
   if guest_files is not None:
    if t!='job-000000' or id not in current or path not in guest_files or guest_files[path][0]!=sha:continue
    at=guest_files[path][1]
   latest=id in current;out.append({'id':id,'path':path,'sha256':sha,'size_bytes':size,'kind':k,'saved_at':at,'latest':latest,'download_url':'/api/artifacts/'+id,'preview_url':'/viewer/'+id if path.lower().endswith(('.stl','.obj')) else '/api/preview/'+id})
  return out
 def tasks(self,worker=None):
  query='select worker,task,title,summary,status,updated_at from tasks where exists(select 1 from current_artifacts c where c.worker=tasks.worker and c.task=tasks.task)';args=()
  if worker:query+=' and worker=?';args=(worker,)
  active={x['id'] for x in json.loads((self.fleet/'roster.json').read_text())['workers']}|{'ubuntu-%02d'%i for i in range(1,7)}|{'windows-%02d'%i for i in range(1,7)}
  out=[]
  for w,t,title,summary,status,at in self.db.execute(query+' order by task desc,worker',args):
   if worker is None and w not in active:continue
   assets=self.artifacts(w,t);current=[x for x in assets if x['latest']];revision=hashlib.sha256(''.join(sorted(x['id'] for x in current)).encode()).hexdigest();out.append({'agent_id':w,'task_id':t,'title':title,'summary':summary,'validation_status':status,'indexed_at':at,'modified_at':max((x['saved_at'] for x in current),default=at),'revision':revision,'has_visual':any(x['kind'] in ('html','image','model3d') and x['size_bytes']>1000 for x in current),'artifact_count':sum(x['latest'] for x in assets),'artifact_url':f'/api/work/{w}/{t}','bundle_url':f'/api/work/{w}/{t}/download','model_previews':[x['preview_url'] for x in assets if x['latest'] and x['path'].endswith('.stl')][:6]})
  return out
 def output_status(self):
  cached=getattr(self,'_last_output_status',None)
  if cached and time.monotonic()-cached[0]<4:return cached[1]
  roster=json.loads((self.fleet/'roster.json').read_text())['workers']
  identities=[w['id'] for w in roster]+['ubuntu-%02d'%i for i in range(1,7)]+['windows-%02d'%i for i in range(1,7)]
  try:publication=json.loads(pathlib.Path('__DGX_LINUX_HOME__/work/gallery-refine-20261028/vm-publication-state.json').read_text())
  except (OSError,ValueError):publication={}
  last=publication.get('last_run',{});result=[];persistent=persistent_workspace_tasks(publication)
  try:operator_publications=json.loads(pathlib.Path(__file__).with_name('operator-publications.json').read_text())
  except (OSError,ValueError):operator_publications={}
  try:active_tasks={w['id']:w.get('task') for w in json.loads((self.fleet/'status.json').read_text()).get('workers',[]) if re.fullmatch(r'job-\d{6}',w.get('task') or '')}
  except (OSError,ValueError):active_tasks={}
  for worker in identities:
   rows=self.db.execute("select a.id,a.path,a.kind,strftime('%Y-%m-%dT%H:%M:%fZ',a.mtime_ns/1000000000.0,'unixepoch'),c.task,a.size,a.sha256 from current_artifacts c join artifacts a on a.id=c.id where c.worker=? order by a.mtime_ns desc,a.path",(worker,)).fetchall()
   active=active_tasks.get(worker)
   workspace=persistent.get(worker)
   if workspace and any(x[4]==workspace and x[2]=='html' for x in rows):active=workspace
   else:workspace=None
   # New molecular cycles export directly into their run-specific www/ folder.
   # A persistent overview can be several days older than those exports.
   esol_run=None
   if worker=='ubuntu-03' and rows:
    latest=rows[0]
    if re.fullmatch(r'run-[a-f0-9]{16}/.+',latest[1]):
     prefix=latest[1].split('/')[0]+'/';active=latest[4];workspace=None
     rows=[x for x in rows if x[4]==active and x[1].startswith(prefix)]
     esol_run=next((x[1] for x in rows if x[2]=='html' and x[1].startswith(prefix+'www/') and self.html_ready(x[0])),None)
   guest_run=None
   if worker.startswith('windows-'):
    active='job-000000'
    guest_run,rows=guest_publication.current_rows(worker,rows)
   # Security selection remains unchanged in scope; only present its existing output.
   manifest_error=None;entrypoint=None;excluded=[]
   manifest_task=active or (rows[0][4] if rows else None)
   if worker!='ubuntu-06':
    manifest_row=next((x for x in rows if x[4]==manifest_task and x[1]=='artifact-manifest.json'),None)
    if manifest_row:
     try:
      mp,_,ms,_=self.asset(manifest_row[0])
      if ms<1024*1024:entrypoint=declared_entrypoint(bind_owned_manifest(scoped_manifest(json.loads(mp.read_text()),worker,manifest_task,workspace),worker,manifest_task,next((w.get("title",w["id"]) for w in roster if w["id"]==worker),worker)),worker,manifest_task)
     except (OSError,ValueError,TypeError) as e:manifest_error=str(e);entrypoint='__publication_not_ready__'
    # Audited legacy CPU-scheduler fixtures are unrelated to the 6G mission.
    if worker=='opencode-05':
     for row in rows:
      if row[1]=='visual/explorer.html':
       try:
        text=self.asset(row[0])[0].read_text(errors='replace')
        if 'Scheduling Explorer' in text and 'FIFO' in text:excluded.append(row[1])
       except OSError:pass
   prior_entries=None
   if worker!='ubuntu-06':
    prior_entries={}
    for previous in (r for r in rows if r[4]!=manifest_task and r[1]=='artifact-manifest.json'):
     try:
      mp,_,ms,_=self.asset(previous[0])
      if ms<1024*1024:
       prior_entries[previous[4]]=declared_entrypoint(bind_owned_manifest(json.loads(mp.read_text()),worker,previous[4],worker),worker,previous[4])
     except (OSError,ValueError,TypeError):prior_entries[previous[4]]='__publication_not_ready__'
   if worker=='openclaw-04':excluded.append('operator-operations-studio/earth.jpg')
   managed=False
   # Operator-owned presentation preference is outside worker workspaces. It only
   # chooses a view of this worker's saved files; acceptance remains independent.
   preferred=operator_publications.get(worker) if worker!='ubuntu-06' else None
   if isinstance(preferred,str):
    try:preferred=declared_entrypoint({'worker':worker,'task':manifest_task,'mission':'Operator presentation','entrypoint':preferred},worker,manifest_task)
    except ValueError:preferred=None
   if preferred:
    for r in rows:
     if r[1]==preferred and r[2]=='html' and self.html_ready(r[0]):
      if r[4]==manifest_task:
       verified_preference=False
       if worker=='openclaw-04' and preferred=='operator-operations-studio/index.html':
        proof=next((x for x in rows if x[4]==manifest_task and x[1]=='operator-operations-studio/operations-data.json'),None)
        if proof and proof[5]<=16*1024*1024:
         try:
          metadata=json.loads(self.asset(proof[0])[0].read_bytes())
          sources=metadata.get('sources',[])
          known=dict(self.db.execute('select c.path,a.sha256 from current_artifacts c join artifacts a on a.id=c.id where c.worker=? and c.task=?',(worker,manifest_task)))
          verified_preference=(metadata.get('worker')==worker and metadata.get('publication_task')==manifest_task and metadata.get('source_task')==manifest_task and 0<len(sources)<=64 and all(x['path'].startswith(manifest_task+'/') and known.get(x['path'].split('/',1)[1])==x['sha256'] for x in sources))
         except (OSError,ValueError,KeyError,TypeError):pass
        # The generated manifest may itself point at an inherited studio.
        # Prefer this job's own ready HTML when the studio lacks matching evidence.
        if not verified_preference:
         native=next((x for x in rows if x[4]==manifest_task and x[1]=='index.html' and x[2]=='html'),None)
         excluded.append(preferred)
         if native and self.html_ready(native[0]):entrypoint='index.html'
         elif entrypoint==preferred:entrypoint=None
         continue
       if entrypoint is None or entrypoint==preferred or verified_preference:entrypoint=preferred;managed=True
      elif prior_entries.get(r[4]) is None:prior_entries[r[4]]=preferred
   # Independently bind operator studios to the worker's immutable catalog objects.
   # The existing native selection and previous-task labels still handle incomplete runs.
   if worker in sandbox_studio.EVIDENCE or worker in sandbox_studio.CAD or worker=='opencode-05':
    folder='evidence-studio' if worker in sandbox_studio.EVIDENCE else 'manufacturing-studio' if worker in sandbox_studio.CAD else 'radio-studio'
    studio_path=folder+'/index.html'
    by_task={}
    for asset_row in rows:by_task.setdefault(asset_row[4],{})[asset_row[1]]=asset_row
    rejected=set()
    for owner,assets in by_task.items():
     studio=assets.get(studio_path)
     if not studio:continue
     def read_proof(name):
      record=assets.get(name)
      if record and 0<record[5]<=300000:return self.asset(record[0])[0].read_bytes()
     matched=sandbox_studio.verified_sandbox_studio(worker,owner,{p:r[6] for p,r in assets.items()},read_proof)
     if matched and self.html_ready(studio[0]):
      if owner==manifest_task:entrypoint=matched;managed=True
      else:prior_entries[owner]=matched
     else:
      rejected.add(studio[0])
      native=assets.get('index.html')
      fallback='index.html' if native and native[2]=='html' else None
      if owner==manifest_task and entrypoint==studio_path:entrypoint=fallback
      elif owner!=manifest_task and prior_entries.get(owner)==studio_path:prior_entries[owner]=fallback
    if rejected:rows=[r for r in rows if r[0] not in rejected]
   if esol_run:entrypoint=esol_run
   # A copied report in the job root can lose its relative data files.
   # Use only the identical report from this run, with its own inputs.
   if worker=='windows-04' and guest_run:
    prefix='experiments/'+guest_run+'/'
    primary=next((r for r in rows if r[1]=='index.html' and r[2]=='html'),None)
    if primary and any(r[1].startswith(prefix+'structures/') and r[1].endswith('.svg') for r in rows):
     entrypoint=next((r[1] for r in rows if r[1].startswith(prefix) and r[2]=='html' and r[6]==primary[6]),entrypoint)
   if worker=='windows-03' and guest_run:
    prefix='experiments/'+guest_run+'/'
    root_html=next((r for r in rows if r[1]=='index.html' and r[2]=='html'),None)
    paths={r[1] for r in rows if r[5]>0}
    if root_html and not {'baseline_metrics.json','results.json'} <= paths:
     for r in rows:
      if (r[1].startswith(prefix) and r[6]==root_html[6] and r[2]=='html' and
          {prefix+'baseline_metrics.json',prefix+'results.json'} <= paths):
       entrypoint=r[1]
       break
   task,current,visual,pictures=select_output(rows,active,worker=='ubuntu-06',self.html_ready,entrypoint,excluded,lambda identity:usable_thumbnail(str(self.asset(identity)[0])),prior_entries)
   stamp=rows[0][3] if rows else None
   revision=hashlib.sha256(''.join(sorted(x[0] for x in current)).encode()).hexdigest()
   entry={'operator_presentation':managed,'presentation_workspace':bool(workspace),'latest_checkpoint_task':rows[0][4] if rows else None,'publication_manifest_error':manifest_error,'manifest_bound':entrypoint is not None and manifest_error is None,'id':worker,'file_count':len(current),'total_file_count':len(rows),'current_task':task,'preview_is_current_task':bool(visual and visual[4]==task),'last_saved_at':stamp,'revision':revision,'preview':{'url':('/viewer/' if visual[1].lower().endswith(('.stl','.obj')) else '/api/preview/')+visual[0],'path':visual[1],'kind':visual[2],'task':visual[4],'saved_at':visual[3]} if visual else None}
   if worker!='ubuntu-06' and (not visual or visual[4]!=task):
    # Expose real, scoped work-in-progress without calling it the finished visualization.
    for name in ('report.md','findings.md','RESEARCH_PLAN.md','progress.json'):
     draft=next((r for r in current if r[1]==name and 0<r[5]<2*1024**2),None)
     if draft:
      entry['current_draft']={'task':task,'path':name,'saved_at':draft[3],'url':'/api/preview/'+draft[0]}
      break
   if worker.startswith('windows-'):
    entry['current_experiment']=guest_run
    if worker=='windows-06':
     field=guest_publication.plasma_field(rows)
     entry['field_record']={'path':field[1],'id':field[0],'size':field[5],'at':field[3]} if field else None
    if not visual and not entry.get('current_draft'):
     draft=next((r for r in rows if r[2] in ('data','report','source') and not r[1].endswith(('/completed.json','first-turn.txt')) and 0<r[5]<2*1024**2),None)
     if draft:entry['current_draft']={'task':task,'path':draft[1],'saved_at':draft[3],'url':'/api/preview/'+draft[0]}
   if visual and worker!='ubuntu-06':entry['preview'].update(presentation_revision(rows,visual,publication_bundle.RENDER_TYPES))
   for picture in pictures:
    if not usable_thumbnail(str(self.asset(picture[0])[0])):continue
    entry['thumbnail']={'url':'/api/preview/'+picture[0],'path':picture[1],'task':picture[4],'saved_at':picture[3]};break
   if worker.startswith('ubuntu-'):
    ident=worker[-2:];station='station1' if int(ident)<=3 else 'station2'
    error=last.get('errors',{}).get(ident) or last.get('errors',{}).get(worker) or last.get('errors',{}).get(station)
    success=publication.get('last_success',{}).get(worker)
    if success is None and worker in last.get('workers',{}):success=last.get('at')
    entry.update(publication_at=success,publication_state='retrying' if error else 'delayed' if not success or time.time()-success>240 else 'current',publication_error='Evidence sync is retrying; last saved outputs retained' if error else None)
   else:entry.update(publication_at=self.updated_at,publication_state='delayed' if self.error or worker in self.worker_errors else 'current',publication_error=self.worker_errors.get(worker) or self.error)
   worker_workbenches.mark(worker,entry,rows)
   try:
    card=json.loads((self.fleet.parent/'constellation-card-previews'/(worker+'.json')).read_bytes())
    visual_revision=(entry.get('preview') or {}).get('revision') or entry['revision']
    if re.fullmatch('[a-f0-9]{64}',card['digest']):
     current=card['revision']==visual_revision and card['current_task']==task
     captured=datetime.datetime.fromtimestamp(card['at'],datetime.timezone.utc).isoformat()
     entry['card_capture' if current else 'last_card_capture']={'url':'/api/card-image/'+worker+'/'+card['digest']+'.jpg','saved_at':captured,'task':card['current_task'],'previous':not current,'path':card.get('artifact_path')}
   except (ValueError,OSError,TypeError,KeyError):pass
   if direct:=direct_publication.select(self,worker,rows):entry["direct_output"]=direct
   if worker=="ubuntu-03" and (direct:=drug_publication.select(self,rows)):entry["direct_output"]=direct
   result_readers.mark(self,worker,entry)
   if worker.startswith('windows-'):
    entry.pop('last_card_capture', None)
    if not visual:entry.pop('card_capture', None)
   if worker!='ubuntu-06':
    # Only current, already published objects. No state, logs or workspace reads.
    scoped=[x for x in rows if x[4]==task and x[1] not in excluded]
    def public_item(x):
     return {'path':x[1][:180],'size':x[5],'id':x[0],'at':x[3]}
    recent=sorted(scoped,key=lambda x:x[3],reverse=True)
    entry['current_files']=[public_item(x) for x in recent[:6]]
    if worker=='windows-06':recent.sort(key=lambda x:x[1].endswith('progress.json'))
    entry['measurements']=[public_item(x) for x in recent if x[1].endswith('.json') and x[5]<512000 and not re.search('manifest|package|tsconfig|config|schema|run-complete',x[1],re.I)][:4]
   if worker in field_baseline.SPECS and task and not entry['preview_is_current_task']:
    try:
     entry['starter']=field_baseline.starter(worker,task)
    except (OSError,ValueError,KeyError,TypeError):pass
   result.append(entry)
  response={'updated_at':utc(),'agents':result}
  self._last_output_status=(time.monotonic(),response)
  return response
 def html_ready(self,identity):
  file,name,_,_=self.asset(identity)
  if not has_visual_markup(str(file)):return False
  # Validate offline script/style dependencies before promoting a partial page.
  import posixpath
  worker,task=self.db.execute('select worker,task from artifacts where id=?',(identity,)).fetchone()
  if radio_render_bundle.applies(self,worker,task,name,identity):
   try:radio_render_bundle.create_manifest(self,worker,task,identity,publication_bundle.RENDER_TYPES)
   except (OSError,ValueError,TypeError,KeyError):return False
  paths={r[0] for r in self.db.execute('select path from current_artifacts where worker=? and task=?',(worker,task))}
  refs=list(html_dependencies(str(file)))
  if worker=='openclaw-03' and 'viewer_data.json' not in paths and "fetchOverride||fetch)('viewer_data.json'" in file.read_text(errors='replace'):
   return False
  if file.stat().st_size<1600:
   # A small declared interactive page can be legitimate. Check literal offline data loads too.
   refs.extend(re.findall(r'''\bfetch\(\s*["']([^"']+)["']\s*\)''',file.read_text(errors='replace')))
  for ref in refs:
   if ref.startswith(('data:','blob:','#')):continue
   if urllib.parse.urlsplit(ref).scheme or ref.startswith(('/', '//')):return False
   target=posixpath.normpath(posixpath.join(posixpath.dirname(name),urllib.parse.unquote(ref.split('?')[0].split('#')[0])))
   if (worker=='ubuntu-03' and target not in paths and
       re.fullmatch(r'run-[0-9a-f]{16}/www/index_[a-zA-Z0-9_-]+[.]html',name) and
       re.fullmatch(r'raw/[a-zA-Z0-9_-]+[.]json',ref) and
       ('fetch("'+ref+'"') in file.read_text(errors='replace').replace(chr(39),'"')):
    target=name.split('/')[0]+'/'+ref
   if target not in paths:return False
  return True
 def asset(self,id):
  row=self.db.execute('select path,sha256,size,kind from artifacts where id=?',(id,)).fetchone()
  if not row:raise FileNotFoundError(id)
  path,sha,size,k=row
  if not re.fullmatch('[a-f0-9]{64}',sha):raise ValueError('Invalid object identity')
  return self.store/'objects'/sha,path,size,k

@lru_cache(maxsize=4096)
def html_dependencies(path):
 from html.parser import HTMLParser
 class Dependencies(HTMLParser):
  def __init__(self):super().__init__();self.refs=[]
  def handle_starttag(self,tag,attrs):
   a=dict(attrs)
   if tag=='script' and a.get('src'):self.refs.append(a['src'])
   if tag=='link' and a.get('rel')=='stylesheet' and a.get('href'):self.refs.append(a['href'])
 p=Dependencies();p.feed(pathlib.Path(path).read_text(errors='replace'));return tuple(p.refs)

@lru_cache(maxsize=4096)
def has_visual_markup(path):
 try:
  text=pathlib.Path(path).read_text(errors='replace')
  if len(text)<1600 and re.search(r'''<pre\b''',text,re.I) and re.search(r'''\bfetch\(\s*["'][^"']+["']\s*\)''',text) and re.search(r'\.textContent\s*=',text):return True
  return bool(re.search(r'<(?:canvas|svg|img|table|iframe|video|button|input|select)\b|document\.createElement|\.innerHTML\s*=|createStudio\s*\(|WebGLRenderer|Plotly\.|echarts\.|new\s+Chart\s*\(|createElement\([\"\']canvas',text,re.I))
 except OSError:return False

def main():
 p=argparse.ArgumentParser();p.add_argument('--fleet-root',required=True);p.add_argument('--store',required=True);p.add_argument('--port',type=int,default=3107);p.add_argument('--bind',default='__DGX_ANY_ADDRESS__');a=p.parse_args();catalog=Catalog(a.fleet_root,a.store)
 from catalog_snapshot import OutputIndex
 output_index=OutputIndex(catalog,interval=4)
 output_index.start()
 def update():
  next_cleanup=0
  while True:
   try:catalog.scan()
   except Exception as e:catalog.error=type(e).__name__+': '+str(e)
   if time.monotonic()>=next_cleanup:
    try:output_retention.maintain(catalog,apply=True)
    except Exception as e:catalog.error=type(e).__name__+': '+str(e)
    next_cleanup=time.monotonic()+300
   time.sleep(30)
 threading.Thread(target=update,daemon=True).start()
 class Handler(http.server.BaseHTTPRequestHandler):
  def log_message(self,*args):pass
  def send_headers(self,code,mime,size,disposition=None,csp=None,cache="no-store"):
   self.send_response(code);self.send_header('Content-Type',mime);self.send_header('Content-Length',str(size));self.send_header('X-Content-Type-Options','nosniff');self.send_header('Cache-Control',cache);self.send_header('Accept-Ranges','bytes')
   origin=self.headers.get('Origin')
   if origin in ('http://__DGX_CORE_HOST__:3105','http://localhost:3105','http://__DGX_LOOPBACK__:3105'):self.send_header('Access-Control-Allow-Origin',origin);self.send_header('Access-Control-Expose-Headers','Content-Range, Content-Length');self.send_header('Vary','Origin')
   if re.fullmatch(r'/api/artifacts/[a-f0-9]{64}',urllib.parse.urlsplit(self.path).path):self.send_header('Access-Control-Allow-Origin','*')
   if disposition:self.send_header('Content-Disposition',disposition)
   if csp:self.send_header('Content-Security-Policy',csp)
  def do_HEAD(self):self.respond(head=True)
  def do_GET(self):self.respond()
  def respond(self,head=False):
   path=urllib.parse.urlsplit(self.path).path
   try:
    card_file=re.fullmatch(r'/api/card-image/([a-z][a-z0-9-]*-\d{2})/([a-f0-9]{64})\.jpg',path)
    if card_file:
     image=catalog.fleet.parent/'constellation-card-previews'/card_file[1]/(card_file[2]+'.jpg')
     try:raw=image.read_bytes()
     except FileNotFoundError:self.send_error(404);return
     self.send_headers(200,'image/jpeg',len(raw),cache='public, max-age=31536000, immutable');self.end_headers()
     if not head:self.wfile.write(raw)
     return
    lab=re.fullmatch(r'/api/lab-view/([a-f0-9]{64})/(.+)',path)
    if lab:return self.send_lab(lab,head)
    bundle=re.fullmatch(r'/api/work/([a-z]+-\d{2})/(job-\d{6})/download',path)
    if bundle:return self.send_bundle(bundle,head)
    if path=='/api/output-status':
     value=output_index.get()
     if value is None:return self.send_error(503,'Output index refreshing')
     return self.json(value,head)
    with catalog.lock:
     if path=='/health':value={'ok':catalog.updated_at is not None and catalog.error is None,'updated_at':catalog.updated_at,'error':catalog.error,'worker_errors':catalog.worker_errors,'skipped_large_or_excess_files':catalog.skipped};return self.json(value,head)
     if path=='/api/work':return self.json({'schema_version':1,'updated_at':catalog.updated_at,'projects':catalog.tasks()},head)
     m=re.fullmatch(r'/api/agents/([a-z]+-\d{2})/work',path)
     if m:return self.json({'agent_id':m[1],'projects':catalog.tasks(m[1])},head)
     m=re.fullmatch(r'/api/work/([a-z]+-\d{2})/(job-\d{6})',path)
     if m:return self.json({'agent_id':m[1],'task_id':m[2],'artifacts':catalog.artifacts(m[1],m[2])},head)
     m=re.fullmatch(r'/(api/artifacts|api/preview|viewer)/([a-f0-9]{64})',path)
     if not m:self.send_error(404);return
     file,name,size,k=catalog.asset(m[2]);mode=m[1];worker=catalog.db.execute('select worker from artifacts where id=?',(m[2],)).fetchone()[0]
    if mode=='api/preview' and k=='html' and worker!='ubuntu-06':
     with catalog.lock:target=publication_bundle.create(catalog,m[2])
     self.send_response(302);self.send_header('Location',target);self.send_header('Cache-Control','no-store');self.send_header('Content-Length','0');self.end_headers();return
    if mode=='viewer':
     if not name.lower().endswith(('.stl','.obj')):self.send_error(415);return
     # A sandboxed iframe has an opaque origin. Serve only the already
     # authorized mesh in this response, without another authenticated fetch.
     import base64
     mesh=base64.b64encode(file.read_bytes()) if 0<size<=32*1024*1024 else b''
     raw=pathlib.Path(__file__).with_name('model-viewer.html').read_bytes().replace(b'ARTIFACT_ID',m[2].encode()).replace(b'INLINE_MESH_BYTES',mesh)
     self.send_headers(200,'text/html; charset=utf-8',len(raw),csp="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors *",cache='private, no-store')
     self.end_headers()
     if not head:self.wfile.write(raw)
     return
    mime=mimetypes.guess_type(name)[0] or 'application/octet-stream';csp="sandbox; default-src 'none'; frame-ancestors *";disposition='attachment; filename="'+pathlib.Path(name).name.replace('"','_')+'"'
    if mode=='api/preview':
     disposition='inline'
     if k in ('source','report','data'):mime='text/plain; charset=utf-8'
     if name.lower().endswith('.svg'):
      mime='image/svg+xml'
      if worker=='windows-04' and size<8*1024**2:
       raw=file.read_bytes().replace(b'&rarr;',b'&#8594;').replace(b'&nbsp;',b'&#160;')
       self.send_headers(200,mime,len(raw),disposition,csp);self.end_headers()
       if not head:self.wfile.write(raw)
       return
     if k=='html':csp="sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; connect-src 'none'; form-action 'none'; frame-ancestors *"
    # Presentation only: canonical downloads and acceptance evidence remain byte-identical.
    if mode=='api/preview' and k=='html' and worker.startswith(('hermes-','opencode-','openclaw-')) and not self.headers.get('Range') and size<4*1024*1024:
     text=file.read_text(errors='replace');css=pathlib.Path(__file__).with_name('report-theme.css').read_text();style='<style data-operator-theme>'+css+'</style>';at=text.lower().find('</head>')
     if at<0:
      match=re.match(r'\s*<!doctype[^>]*>',text,re.I);at=match.end() if match else 0
     raw=(text[:at]+style+text[at:]).encode();self.send_headers(200,'text/html; charset=utf-8',len(raw),'inline',csp);self.end_headers()
     if not head:self.wfile.write(raw)
     return
    range=self.headers.get('Range');start=0;end=size-1;code=200
    if range:
     match=re.fullmatch(r'bytes=(\d+)-(\d*)',range)
     if not match or int(match[1])>=size:self.send_error(416);return
     start=int(match[1]);end=min(size-1,int(match[2])) if match[2] else size-1
     if end<start:self.send_error(416);return
     code=206
    self.send_headers(code,mime,end-start+1,disposition,csp)
    if code==206:self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
    self.end_headers()
    if not head:
     with file.open('rb') as f:
      f.seek(start);left=end-start+1
      while left:
       chunk=f.read(min(left,1024*1024))
       if not chunk:break
       self.wfile.write(chunk);left-=len(chunk)
   except FileNotFoundError:self.send_error(404)
   except (BrokenPipeError,ConnectionResetError):pass
  def send_lab(self,match,head):
   packed=re.fullmatch(r'_aec/geometry/([a-z0-9_-]{1,64})\.json',match[2])
   if packed:
    try:
     with catalog.lock:
      allowed=catalog.db.execute("select 1 from render_bundles where id=? and worker='ubuntu-01'",(match[1],)).fetchone()
     if not allowed:raise FileNotFoundError()
     from aec_geometry import project_bytes
     raw=project_bytes(catalog,match[1],packed[1])
    except (OSError,ValueError,KeyError,TypeError):self.send_error(404);return
    self.send_headers(200,'application/json',len(raw),'inline',cache='private, max-age=31536000, immutable')
    self.send_header('Access-Control-Allow-Origin','*');self.send_header('Cross-Origin-Resource-Policy','cross-origin');self.end_headers()
    if not head:self.wfile.write(raw)
    return
   try:
    manual=match[2] in ('manual-space.html','manual-fleet.js')
    asset={'manual-space.html':'space.html','manual-fleet.js':'fleet.js','flight-viewer.js':'fleet.js'}.get(match[2],match[2])
    with catalog.lock:
     file,name,size,k,mime=publication_bundle.resolve(catalog,match[1],asset)
     if (manual or match[2]=='flight-viewer.js') and catalog.db.execute('select worker from render_bundles where id=?',(match[1],)).fetchone()[0]!='ubuntu-02':raise FileNotFoundError()
    csp=publication_bundle.policy(self.headers.get('X-Forwarded-Host') or self.headers.get('Host','localhost:3107'),match[1])
   except (ValueError,KeyError,FileNotFoundError):
    # Expired published bundles are normal. Let isolated viewers read the
    # status without exposing any catalog details or changing the sandbox.
    self.send_response(404)
    self.send_header('Access-Control-Allow-Origin','null')
    self.send_header('Cache-Control','no-store')
    self.send_header('Content-Length','0')
    self.end_headers()
    return
   raw=None
   enhanced=match[2] in ('manual-fleet.js','flight-viewer.js')
   if enhanced:
    text=file.read_text()
    try:text=flight_visuals.enhance(text)
    except ValueError:
     if manual:self.send_error(409,'Spaceflight renderer is incompatible with manual mode');return
    if manual:text+=pathlib.Path(__file__).with_name('manual-flight-adapter.js').read_text()
    raw=text.encode();size=len(raw)
   if k=='html' and size<12*1024**2:
    with catalog.lock:worker=catalog.db.execute('select worker from render_bundles where id=?',(match[1],)).fetchone()[0]
    text=file.read_text(errors='replace');shell=pathlib.Path(__file__).with_name('lab-shell.js').read_text()
    # Repair malformed quoting in worker presentation code only. Keep the
    # exact published source and all measurements unchanged for downloads.
    if worker=='openclaw-06' and match[2].endswith('design-review/index.html'):
     # The plane-strain study reports two mesh changes in percent. A missing
     # beam check is not zero. Preserve the original asset and solver data.
     legacy="Refining each spoke from 36 to 72 segments changed stiffness by '+fmt(100*d.checks.mesh_change,3)+'%. The straight-beam reference agreed to '+d.checks.straight_error.toExponential(1)+' relative error."
     if legacy in text:
      text=text.replace("'"+legacy+"'", """(Number.isFinite(d.checks?.mesh_change_radial_pct)&&Number.isFinite(d.checks?.mesh_change_tangential_pct))?
       'Mesh refinement · radial '+fmt(d.checks.mesh_change_radial_pct,3)+'% · tangential '+fmt(d.checks.mesh_change_tangential_pct,3)+'%':
       (Number.isFinite(d.checks?.mesh_change)&&Number.isFinite(d.checks?.straight_error))?'"""+legacy+"""':'No matched mesh check reported.'""")
    if worker=='opencode-06':
     text=text.replace("html+='</table><h2>Raw Data</h2><pre>`+JSON.stringify(", "html+=`</table><h2>Raw Data</h2><pre>`+JSON.stringify(")
    if worker=='hermes-08':
     text=text.replace("d2′'s fitter input", "d2′’s fitter input")
     text=text.replace("x.gate.twin_priority+')'):'')):'';", "x.gate.twin_priority+')':'') ):'');")
     # Match the E9 abscissa to the actual unfiltered plotted series.
     text=text.replace('const ms=view.map(r=>r.m);\n const xs=ms.map', 'const ms=rungs.map(r=>r.m);\n const xs=ms.map')
    if worker=='openclaw-07':
     text=text.replace("${c.detail}</td></tr>').join('');","${c.detail}</td></tr>`).join('');")
    if worker=='opencode-03':
     # Duplicate classic script tags redeclare top-level lexical constants.
     seen_scripts=set()
     def first_tag(m):
      if m[1] in seen_scripts:return ''
      seen_scripts.add(m[1]);return m[0]
     text=re.sub(r'<script src="(data_run[0-9]+\.js)"></script>',first_tag,text)
    if worker=='ubuntu-03' and re.fullmatch(r'run-[0-9a-f]{16}/www/index_[a-zA-Z0-9_-]+[.]html',name):
     # A run's www and raw folders are siblings. Only remap a missing
     # literal JSON dependency if this exact immutable bundle contains it.
     with catalog.lock:
      paths=json.loads(catalog.db.execute('select manifest from render_bundles where id=?',(match[1],)).fetchone()[0])
     def repair_location(m):
      ref=m[2];base=name.split('/')[0]+'/'
      if base+'www/'+ref in paths or base+ref not in paths:return m[0]
      return 'fetch('+m[1]+'../'+ref+m[1]
     text=re.sub(r"""fetch[(](["'])(raw/[a-zA-Z0-9_-]+[.]json)\1""",repair_location,text)
    if worker=='ubuntu-03':text=drug_publication.present(text,name)
    if worker in ('openclaw-02','opencode-01'):text=basic_tables.present(worker,name,text)
    if worker=='ubuntu-02' and name=='space.html':
     script='manual-fleet.js' if manual else 'flight-viewer.js'
     text,n=re.subn(r"""(\bsrc=["'])(?:\./)?fleet\.js(["'])""",lambda m:m[1]+script+m[2],text,count=1)
     if manual and n!=1:self.send_error(409,'Spaceflight entry is incompatible with manual mode');return
    # Worker supplied an elevation array to a renderer expecting a grid object.
    # Restore metadata from its own coordinate grid; never synthesize elevations.
    if worker=='windows-03' and 'function drawHeat(canvasId, data, colFn)' in text:
     # Pass through only the original worker grids. Null cells have no measurement.
     if 'const GRID = {"elevation_m":' in text:
      text=text.replace("drawHeat('heat', GRID,", "drawHeat('heat', GRID.elevation_m,")
     if 'const SLOPE = {"rows":' in text and '"data": [[' in text:
      text=text.replace("drawHeat('slope', SLOPE,", "drawHeat('slope', SLOPE.data,")
     text=text.replace('const v=data[i][j]; ctx.fillStyle=colFn(norm(v));','const v=data[i][j]; if(!Number.isFinite(v))continue; ctx.fillStyle=colFn(norm(v));')
     text=text.replace('row.forEach(v=>{if(v<min)min=v;if(v>max)max=v;', 'row.forEach(v=>{if(!Number.isFinite(v))return;if(v<min)min=v;if(v>max)max=v;')
    if worker=='windows-03' and 'function renderBands(' in text and 'const BASELINE = ' in text:
     for field in ('north_mean_m','south_mean_m'):
      key='BASELINE.'+field
      text=text.replace(key+'.toFixed(3)', '('+key+"?.toFixed(3) ?? 'Not reported')")
    if worker=='windows-04' and 'const points=[' in text and '"covered":' in text:
     # The solver has already classified each prediction using the unrounded interval.
     text=text.replace('Math.abs(p.measured-p.pred)<=q_hat?', '(p.covered ?? (p.lower<=p.measured && p.measured<=p.upper))?')
    if worker=='windows-04' and 'const topErrors=[' in text and 'e.svg_path' in text:
     # Use image-only SVG rendering. The worker may have copied the
     # HTML out of the run folder but left its structures there.
     text=text.replace('<object type="image/svg+xml" data="', '<img alt="Molecular structure" src="').replace('height="120"></object>', 'height="120">')
    if worker=='windows-03' and '// mesh legend dynamic update' in text:
     adapter="""if(Array.isArray(MESH)&&typeof SGRID==='object'&&Number.isInteger(Math.sqrt(MESH.length))){Object.assign(MESH,{heights:MESH.slice(),grid_n:Math.sqrt(MESH.length),min_m:MESH.reduce((a,b)=>Math.min(a,b),Infinity),max_m:MESH.reduce((a,b)=>Math.max(a,b),-Infinity),north:SGRID.north,south:SGRID.south,east:SGRID.east,west:SGRID.west});}\n"""
     text=text.replace('// mesh legend dynamic update',adapter+'// mesh legend dynamic update',1)
     text=re.sub(r'Math\.min\(\.\.\.([A-Za-z_][A-Za-z0-9_]*)\)',r'\1.reduce((a,b)=>Math.min(a,b),Infinity)',text)
     text=re.sub(r'Math\.max\(\.\.\.([A-Za-z_][A-Za-z0-9_]*)\)',r'\1.reduce((a,b)=>Math.max(a,b),-Infinity)',text)
     text=text.replace('Land / Water coverage (measured)','Elevation-threshold coverage (not a water mask)').replace('Land / Water Coverage','Elevation-threshold coverage')
     text=text.replace("const gl = canvas.getContext('webgl');", "const gl = canvas.getContext('webgl'); if(gl)gl.getExtension('OES_element_index_uint');")
     text=text.replace('s+=a[i*4+k]*b[k*4+j]; r[i*4+j]=s;', 's+=a[k*4+i]*b[j*4+k]; r[j*4+i]=s;')
     text=text.replace('canvas.width = canvas.clientWidth*devicePixelRatio; canvas.height = canvas.clientHeight*devicePixelRatio;', 'const w=Math.round(canvas.clientWidth*devicePixelRatio),h=Math.round(canvas.clientHeight*devicePixelRatio);if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h;}')



    if worker=='windows-06':
     text=text.replace("loadJSON('data/experiment_A_highres_v200_vis.json')", "loadJSON('data/experiment_A_highres_v200_vis.json').catch(()=>null)")
     text=text.replace('initConvCompare(); initEnergyConvCompare(); initHighRes();', 'initConvCompare(); initEnergyConvCompare(); if(expHighRes)initHighRes();')
    if worker=='windows-04':
     text=text.replace('new ResizeObserver(resize).observe(canvas); resize();','new ResizeObserver(()=>{resize();draw()}).observe(canvas); resize();')
     text=text.replace('function project(p){const cosX=', 'let fitCenter=[0,0,0],fitExtent=1;function project(p){p=p.map((v,i)=>v-fitCenter[i]);const cosX=')
     text=text.replace('x:x1*f*scale+w/2,y:y1*f*scale+h/2', 'x:x1*f*scale*Math.min(w,h)*.55/fitExtent+w/2,y:y1*f*scale*Math.min(w,h)*.55/fitExtent+h/2')
     text=text.replace('function draw(){const c=DATA.compounds[sel.value];', 'function draw(){const c=DATA.compounds[sel.value];const bounds=c.atoms.reduce((b,a)=>b.map((p,i)=>[Math.min(p[0],a.xyz[i]),Math.max(p[1],a.xyz[i])]),[[Infinity,-Infinity],[Infinity,-Infinity],[Infinity,-Infinity]]);fitCenter=bounds.map(p=>(p[0]+p[1])/2);fitExtent=Math.hypot(...bounds.map(p=>p[1]-p[0]))||1;')

     text=text.replace('Validation PASS','Internal checks passed').replace('Validation: PASS','Internal checks: passed; independent scientific qualification not established')
     text=text.replace("ctx.fillStyle='#040608';ctx.fillRect(0,0,w,h);", "const bg=ctx.createRadialGradient(w*.45,h*.4,5,w*.5,h*.5,Math.max(w,h)*.7);bg.addColorStop(0,'#173445');bg.addColorStop(1,'#060f1b');ctx.fillStyle=bg;ctx.fillRect(0,0,w,h);")
     text=text.replace('for(const a of atoms){const p=project(a.xyz);', 'for(const a of [...atoms].sort((a,b)=>project(b.xyz).z-project(a.xyz).z)){const p=project(a.xyz);')
     text=text.replace("const r=a.element==='H'?4:8;ctx.fillStyle=col;", "const r=a.element==='H'?5:11;const glow=ctx.createRadialGradient(p.x-r*.32,p.y-r*.4,r*.08,p.x,p.y,r);glow.addColorStop(0,'#f3fbff');glow.addColorStop(.28,col);glow.addColorStop(1,'#112333');ctx.fillStyle=glow;")
    if worker=='windows-05' and 'const transformed = new Array(verts.length);' in text:
     text=text.replace(".join('\n')",".join('\\n')")
     text=text.replace('const transformed = new Array(verts.length);', "const fitBounds=verts.reduce((b,v)=>b.map((p,i)=>[Math.min(p[0],v[i]),Math.max(p[1],v[i])]),[[Infinity,-Infinity],[Infinity,-Infinity],[Infinity,-Infinity]]);const fitCenter=fitBounds.map(p=>(p[0]+p[1])/2),fitSpan=Math.hypot(...fitBounds.map(p=>p[1]-p[0]))||1;let lastDrawKey='',lastDrawAt=0;const transformed = new Array(verts.length);")
     text=text.replace('const f=dist/(dist+z*0.2+200);\n    return {x:x*f+W/2,y:y*f+H/2,z:z};', 'const c=matRotate(fitCenter,rotX,rotY),f=Math.min(W,H)*0.78/(fitSpan+70*explodeFactor)*(420/dist);return {x:(x-c[0])*f+W/2,y:(y-c[1])*f+H/2,z:z};')
     text=text.replace('const scale = 22.0;', 'const scale = 1.0;')
     text=text.replace('function draw(){', "function draw(){const now=performance.now(),key=[rotX,rotY,dist,mode,wire,dimsOn,explodeOn,explodeFactor,W,H].join('|');if(document.hidden||now-lastDrawAt<50||(!autoRotate&&key===lastDrawKey)){requestAnimationFrame(draw);return}lastDrawAt=now;lastDrawKey=key;")
     text=text.replace('ctx.fillStyle=base;\n        ctx.globalAlpha=0.85*shade;', "const rgb=[1,3,5].map(i=>Math.round(parseInt(base.slice(i,i+2),16)*shade));ctx.fillStyle='rgb('+rgb.join(',')+')';ctx.globalAlpha=1;")

    if worker=='openclaw-01' and '<h1>Corpus Engineering - Document Browser</h1>' in text:
     with catalog.lock:
      bundle_files=json.loads(catalog.db.execute('select manifest from render_bundles where id=?',(match[1],)).fetchone()[0])
     required={'raw/version_index.json','raw/corpus_parsed.jsonl','raw/chunks.jsonl','raw/retrieval_results.json'}
     if required.issubset(bundle_files):
      text=pathlib.Path(__file__).with_name('corpus-browser.html').read_text()
      shell=''
    if direct_publication.custom_layout(worker,name,text) or (worker in ('openclaw-02','opencode-01') and 'data-analysis-tables=' in text):shell=''
    if worker=='opencode-06' and 'minority-mechanism probe' in text[:2048]:
     text=text.replace("cells && R.cells['d22c8']", "R.cells && R.cells['d22c8']")
    if worker in result_readers.FORMATS and urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get('worker-view')!=['1']:
     text=result_readers.present(catalog,match[1],worker,name,text)
     if '<html lang="en" data-result-reader>' in text:shell=''
    if worker in worker_workbenches.WORKERS and urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get('worker-view')!=['1']:
     upgraded=worker_workbenches.present(catalog,match[1],worker,name)
     if upgraded is not None:text=upgraded;shell=''
    health=pathlib.Path(__file__).with_name('publication-health.js').read_text()
    text=re.sub(r'(<head\b[^>]*>)',lambda m:m[0]+'<script>'+health+'</script>',text,count=1,flags=re.I)
    text=re.sub(r'<body\b', '<body data-publication-worker="'+worker+'"',text,count=1,flags=re.I)
    with catalog.lock:published=json.loads(catalog.db.execute('select manifest from render_bundles where id=?',(match[1],)).fetchone()[0])
    import posixpath
    refs=re.findall(r'''(?:fetch|loadJSON)\(\s*["']([^"']+)["']''',text)
    missing=sorted({r for r in refs if not r.startswith(('http:','https:','/','data:','blob:')) and posixpath.normpath(posixpath.join(posixpath.dirname(name),r.split('?')[0])) not in published})
    notice='<script type="application/json" id="publication-missing">'+json.dumps(missing).replace('<','\\u003c')+'</script>'
    injection=notice+'<script data-publication-shell>'+shell+'</script>'
    end=text.lower().rfind('</body>');text=text[:end]+injection+text[end:] if end>=0 else text+injection
    raw=text.encode();size=len(raw)
   self.send_headers(200,mime,size,'inline',csp,cache='no-store' if k=='html' or enhanced else 'private, max-age=31536000, immutable')
   # Only immutable published lab assets are readable by opaque sandbox frames.
   self.send_header('Access-Control-Allow-Origin','*');self.send_header('Cross-Origin-Resource-Policy','cross-origin');self.send_header('Referrer-Policy','no-referrer');self.end_headers()
   if not head:
    if raw is not None:self.wfile.write(raw)
    else:
     with file.open('rb') as f:shutil.copyfileobj(f,self.wfile)
  def send_bundle(self,bundle,head):
   with catalog.lock:
    assets=[x for x in catalog.artifacts(bundle[1],bundle[2]) if x['latest']]
    objects=[(catalog.asset(x['id'])[0],x['path']) for x in assets]
   if not assets:self.send_error(404);return
   if sum(x['size_bytes'] for x in assets)>256*1024**2:self.send_error(413,'Download individual files for this large release');return
   with tempfile.TemporaryFile() as archive:
    with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_STORED) as z:
     for obj,name in objects:z.write(obj,arcname=name)
    length=archive.tell();archive.seek(0);self.send_headers(200,'application/zip',length,'attachment; filename="'+bundle[1]+'-'+bundle[2]+'.zip"');self.end_headers()
    if not head:shutil.copyfileobj(archive,self.wfile)
  def json(self,value,head=False):
   raw=json.dumps(value).encode();self.send_headers(200,'application/json',len(raw));self.end_headers()
   if not head:self.wfile.write(raw)
 http.server.ThreadingHTTPServer((a.bind,a.port),Handler).serve_forever()
if __name__=='__main__':main()
