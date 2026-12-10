"""Read-only, bounded export of saved VM evidence. No arbitrary path arguments."""
import io,json,os,sys,tarfile,time,stat
from pathlib import Path
ALLOWED={'.md','.txt','.json','.jsonl','.csv','.tsv','.py','.js','.ts','.css','.html','.scad','.stl','.obj','.mtl','.png','.jpg','.jpeg','.webp','.pdf','.svg','.step','.stp','.fcstd','.glb','.gltf','.ply'}
def safe_open(root,relative):
 fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
 try:
  for part in relative.parts[:-1]:
   nxt=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd);os.close(fd);fd=nxt
  result=os.open(relative.name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=fd)
  if not stat.S_ISREG(os.fstat(result).st_mode):os.close(result);raise ValueError('Not a regular file')
  return os.fdopen(result,'rb')
 finally:os.close(fd)
r=Path('__DGX_GUEST_HOME__/workloads/evidence');seen=json.loads(sys.stdin.read() or '{}');records=[];skipped=[];total=0
# Named experiments and recent cycles are retained alongside top-level summary files.
def recent(paths,n):return sorted(paths,key=lambda p:p.stat().st_mtime)[-n:]
roots=[]
if r.is_dir() and not r.is_symlink():
 dirs=[p for p in r.iterdir() if p.is_dir() and not p.is_symlink() and not p.name.startswith('.')]
 roots=recent([p for p in dirs if p.name.startswith('cycle-')],12)+recent([p for p in dirs if not p.name.startswith('cycle-')],8)
files=[p for root in roots for p in root.rglob('*') if p.is_file()]+([p for p in r.iterdir() if p.is_file()] if r.exists() else [])
files.sort(key=lambda p:p.stat().st_mtime,reverse=True)
with tarfile.open(fileobj=sys.stdout.buffer,mode='w|') as archive:
 for f in files[:1500]:
  rel=f.relative_to(r);key=str(rel)
  if f.suffix.lower() not in ALLOWED or any(part.startswith('.') or part in {'node_modules','__pycache__','.git','logs'} for part in rel.parts):continue
  if f.is_symlink() or any(p.is_symlink() for p in f.parents if p!=r.parent and r in [p,*p.parents]):continue
  try:
   st=f.stat();fingerprint=[st.st_size,st.st_mtime_ns]
   if seen.get(key)==fingerprint:continue
   if st.st_size>128*1024**2 or total+st.st_size>160*1024**2:skipped.append(key);continue
   with safe_open(r,rel) as source:
    before=os.fstat(source.fileno())
    if [before.st_size,before.st_mtime_ns]!=fingerprint:continue
    data=source.read(128*1024**2+1);after=os.fstat(source.fileno())
   if [after.st_size,after.st_mtime_ns]!=fingerprint:continue
   info=tarfile.TarInfo('files/'+key);info.size=len(data);info.mtime=st.st_mtime;archive.addfile(info,io.BytesIO(data));total+=len(data);records.append({'path':key,'fingerprint':fingerprint})
  except (OSError,ValueError):continue
 data=json.dumps({'records':records,'deferred':skipped,'at':time.time()}).encode();info=tarfile.TarInfo('manifest.json');info.size=len(data);archive.addfile(info,io.BytesIO(data))
