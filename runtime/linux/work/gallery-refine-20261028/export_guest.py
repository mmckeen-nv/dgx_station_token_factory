"""Read-only, bounded export of saved VM evidence. No arbitrary path arguments."""
import io,json,os,sys,tarfile,time,stat
from pathlib import Path
ALLOWED={'.md','.txt','.json','.jsonl','.csv','.tsv','.py','.js','.mjs','.ts','.css','.html','.scad','.stl','.obj','.mtl','.png','.jpg','.jpeg','.webp','.pdf','.svg','.step','.stp','.fcstd','.glb','.gltf','.ply'}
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
def export_files(root):
 if root.name=='aec-current':
  # The studio keeps immutable mesh history. Only the active project heads
  # belong in the live bundle. Read each project's exact revision from CAD.
  with safe_open(root,Path('data/portfolio.json')) as source:projects=json.load(source)['projects']
  yield from (p for p in root.iterdir() if p.is_file() and not p.is_symlink())
  for folder in ('data','vendor'):
   if not (root/folder).is_symlink():yield from (p for p in (root/folder).rglob('*') if p.is_file())
  for project in projects:
   inv=Path(project['inventory_url'])
   if len(inv.parts)!=5 or inv.parts[:3]!=('models',project['key'],'revisions') or inv.name!='inventory.json' or '..' in inv.parts or inv.is_absolute():raise ValueError('Invalid AEC revision')
   yield root/inv
   for obj in project['inventory']:
    asset=Path(obj['file'])
    relative=Path('models')/project['key']/asset
    if not relative.is_relative_to(inv.parent) or '..' in relative.parts or asset.is_absolute():raise ValueError('Invalid AEC mesh')
    yield root/relative
 elif root.name=='portfolio' and (r/'aec-current/data/portfolio.json').is_file():
  # Legacy intermediate CAD exports are stored here as well as the versioned
  # studio. Native work and metrics already travel with the recent cycles.
  yield from (p for p in root.iterdir() if p.is_file() and not p.is_symlink())
 else:
  yield from (p for p in root.rglob('*') if p.is_file())
files=[p for root in roots for p in export_files(root)]+([p for p in r.iterdir() if p.is_file()] if r.exists() else [])
files.sort(key=lambda p:p.stat().st_mtime,reverse=True)
with tarfile.open(fileobj=sys.stdout.buffer,mode='w|') as archive:
 for f in files:
  rel=f.relative_to(r);key=str(rel)
  ephemeris_asset = key in {'spaceflight-current/fleet-index.bin',*(f'spaceflight-current/ephemerides/{moon}.bin' for moon in ('io','europa','ganymede','callisto'))}
  if (f.suffix.lower() not in ALLOWED and not ephemeris_asset) or any(part.startswith('.') or part in {'node_modules','__pycache__','.git','logs'} for part in rel.parts):continue
  if f.is_symlink() or any(p.is_symlink() for p in f.parents if p!=r.parent and r in [p,*p.parents]):continue
  try:
   st=f.stat();fingerprint=[st.st_size,st.st_mtime_ns]
   if seen.get(key)==fingerprint:continue
   if len(records)>=(12000 if rel.parts[0]=='aec-current' else 1500):skipped.append(key);continue
   # Allow one complete Spaceflight refresh after a clean catalog reset.
   # Other guests keep the existing export budget.
   budget=(192 if key.startswith('spaceflight-current/') else 160)*1024**2
   if st.st_size>128*1024**2 or total+st.st_size>budget:skipped.append(key);continue
   with safe_open(r,rel) as source:
    before=os.fstat(source.fileno())
    if [before.st_size,before.st_mtime_ns]!=fingerprint:continue
    data=source.read(128*1024**2+1);after=os.fstat(source.fileno())
   if [after.st_size,after.st_mtime_ns]!=fingerprint:continue
   info=tarfile.TarInfo('files/'+key);info.size=len(data);info.mtime=st.st_mtime;archive.addfile(info,io.BytesIO(data));total+=len(data);records.append({'path':key,'fingerprint':fingerprint})
  except (OSError,ValueError):continue
 data=json.dumps({'records':records,'deferred':skipped,'at':time.time()}).encode();info=tarfile.TarInfo('manifest.json');info.size=len(data);archive.addfile(info,io.BytesIO(data))
