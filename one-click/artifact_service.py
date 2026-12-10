"""Versioned publication of agent deliverables; never serves state or arbitrary workspace paths."""
import datetime,hashlib,json,os,pathlib,re,sqlite3,threading,shutil
ALLOWED={'.md','.txt','.json','.csv','.tsv','.py','.js','.ts','.tsx','.jsx','.css','.html','.scad','.stl','.obj','.mtl','.png','.jpg','.jpeg','.webp','.pdf','.toml','.yaml','.yml','.svg','.step','.stp'}
SKIP={'node_modules','.git','.venv','__pycache__','inputs','reference','state','logs'}
def utc():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def kind(path):
 ext=pathlib.Path(path).suffix.lower()
 return 'model3d' if ext in ('.stl','.obj','.step','.stp') else 'image' if ext in ('.png','.jpg','.jpeg','.webp') else 'html' if ext=='.html' else 'pdf' if ext=='.pdf' else 'report' if ext in ('.md','.txt') else 'data' if ext in ('.json','.csv','.tsv') else 'source'
class Catalog:
 def __init__(self,fleet,store):
  self.fleet=pathlib.Path(fleet);self.store=pathlib.Path(store);(self.store/'objects').mkdir(parents=True,exist_ok=True);self.lock=threading.RLock()
  self.db=sqlite3.connect(self.store/'catalog.sqlite',check_same_thread=False);self.db.execute('pragma journal_mode=WAL')
  self.db.executescript('''CREATE TABLE IF NOT EXISTS artifacts(id TEXT PRIMARY KEY,worker TEXT,task TEXT,path TEXT,sha256 TEXT,size INTEGER,mtime_ns INTEGER,kind TEXT,recorded_at TEXT);
CREATE INDEX IF NOT EXISTS by_task ON artifacts(worker,task,path,mtime_ns);
CREATE TABLE IF NOT EXISTS current_artifacts(worker TEXT,task TEXT,path TEXT,id TEXT,PRIMARY KEY(worker,task,path));
CREATE TABLE IF NOT EXISTS tasks(worker TEXT,task TEXT,title TEXT,summary TEXT,status TEXT,updated_at TEXT,PRIMARY KEY(worker,task));''');self.db.commit()
  self.updated_at=None;self.error=None;self.skipped=0
 def publish(self,worker,task,root,file):
  rel=file.relative_to(root)
  if file.suffix.lower() not in ALLOWED or any(p.startswith('.') or p in SKIP for p in rel.parts):return
  if file.is_symlink() or any(p.is_symlink() for p in file.parents if p!=root.parent and root in [p,*p.parents]):return
  st=file.stat()
  if not file.is_file() or st.st_size>128*1024**2:self.skipped+=1;return
  old=self.db.execute('select a.size,a.mtime_ns from artifacts a join current_artifacts c on c.id=a.id where c.worker=? and c.task=? and c.path=?',(worker,task,str(rel))).fetchone()
  if old==(st.st_size,st.st_mtime_ns):return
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
 def scan(self):
  disk=os.statvfs(self.store)
  if disk.f_bavail*disk.f_frsize<20*1024**3:raise RuntimeError('Artifact publication paused: less than 20 GiB free')
  accepted=set()
  for line in (self.fleet/'events.jsonl').read_text().splitlines():
   try:
    e=json.loads(line)
    if e.get('kind')=='case-accepted':accepted.add((e['worker'],e['task']))
   except (ValueError,KeyError):pass
  roster=json.loads((self.fleet/'roster.json').read_text());roster=roster if isinstance(roster,list) else roster['workers']
  with self.lock,self.db:
   for w in roster:
    base=self.fleet/'workers'/w['id']/'workspace/deliverables'
    if not base.exists() or base.is_symlink():continue
    for root in sorted(base.iterdir()):
     if not re.fullmatch(r'job-\d{6}',root.name) or root.is_symlink() or not root.is_dir():continue
     title=w.get('title',w['id']);summary='';manifest=root/'artifact-manifest.json'
     if manifest.is_file() and not manifest.is_symlink() and manifest.stat().st_size<1024*1024:
      try:
       m=json.loads(manifest.read_text());title=str(m.get('title') or title)[:300];summary=str(m.get('summary') or '')[:3000]
      except (ValueError,OSError):pass
     self.db.execute('insert or replace into tasks values(?,?,?,?,?,?)',(w['id'],root.name,title,summary,'verified' if (w['id'],root.name) in accepted else 'in_progress',utc()))
     n=0
     for parent,dirs,files in os.walk(root,followlinks=False):
      dirs[:]=[d for d in dirs if not d.startswith('.') and d not in SKIP and not (pathlib.Path(parent)/d).is_symlink()]
      for name in files:
       n+=1
       if n>500:break
       try:self.publish(w['id'],root.name,root,pathlib.Path(parent)/name)
       except (FileNotFoundError,PermissionError):continue
      if n>500:self.skipped+=1;break
   self.updated_at=utc();self.error=None
 def artifacts(self,w,t):
  rows=self.db.execute('select id,path,sha256,size,kind,recorded_at from artifacts where worker=? and task=? order by recorded_at desc,id',(w,t)).fetchall();current={x[0] for x in self.db.execute('select id from current_artifacts where worker=? and task=?',(w,t))};out=[]
  for id,path,sha,size,k,at in rows:
   latest=id in current;out.append({'id':id,'path':path,'sha256':sha,'size_bytes':size,'kind':k,'saved_at':at,'latest':latest,'download_url':'/api/artifacts/'+id,'preview_url':'/viewer/'+id if path.lower().endswith('.stl') else '/api/preview/'+id})
  return out
 def tasks(self,worker=None):
  query='select worker,task,title,summary,status,updated_at from tasks';args=()
  if worker:query+=' where worker=?';args=(worker,)
  out=[]
  for w,t,title,summary,status,at in self.db.execute(query+' order by task desc,worker',args):
   assets=self.artifacts(w,t);out.append({'agent_id':w,'task_id':t,'title':title,'summary':summary,'validation_status':status,'indexed_at':at,'artifact_count':sum(x['latest'] for x in assets),'artifact_url':f'/api/work/{w}/{t}','bundle_url':f'/api/work/{w}/{t}/download','model_previews':[x['preview_url'] for x in assets if x['latest'] and x['path'].endswith('.stl')][:6]})
  return out
 def asset(self,id):
  row=self.db.execute('select path,sha256,size,kind from artifacts where id=?',(id,)).fetchone()
  if not row:raise FileNotFoundError(id)
  path,sha,size,k=row
  if not re.fullmatch('[a-f0-9]{64}',sha):raise ValueError('Invalid object identity')
  return self.store/'objects'/sha,path,size,k
