"""Readiness of the radio city viewer's actual, immutable published dependencies.

This validates transport/schema/identity closure, not scientific acceptance. It
never edits worker artifacts, executes worker code, or rewrites declared hashes.
"""
import hashlib,json,pathlib,posixpath,re,math
from html.parser import HTMLParser
WORKER='opencode-05'
MAX_FILE=32*1024*1024
MAX_TOTAL=96*1024*1024
_CACHE={}
def local(value,base=''):
 if not isinstance(value,str) or not value or re.search(r'[:\\?#\x00]',value) or value.startswith('/') or any(x in ('','..') or x.startswith('.') and x!='.' for x in value.split('/')):raise ValueError('Invalid radio dependency path')
 result=posixpath.normpath(posixpath.join(posixpath.dirname(base),value))
 if result.startswith('../') or result.startswith('/'):raise ValueError('Radio dependency escapes publication')
 return result

def applies(catalog,worker,task,entry,identity=None):
 if worker!=WORKER or entry!='index.html':return False
 if identity is None:
  row=catalog.db.execute('select id from current_artifacts where worker=? and task=? and path=?',(worker,task,entry)).fetchone()
  if not row:return False
  identity=row[0]
 file,_,size,_=catalog.asset(identity)
 return 0<size<1024*1024 and 'city-viewer.js' in file.read_text(errors='replace')

class Dependencies(HTMLParser):
 def __init__(self):super().__init__();self.refs=[]
 def handle_starttag(self,tag,attrs):
  a=dict(attrs)
  if tag=='script' and a.get('src'):self.refs.append(a['src'])
  if tag=='link' and a.get('rel')=='stylesheet' and a.get('href'):self.refs.append(a['href'])

def create_manifest(catalog,worker,task,identity,render_types):
 rows=catalog.db.execute('select c.path,c.id,a.sha256,a.size from current_artifacts c join artifacts a on a.id=c.id where c.worker=? and c.task=?',(worker,task)).fetchall()
 assets={p:(i,h,n) for p,i,h,n in rows};entry=catalog.db.execute('select path,sha256,size from artifacts where id=? and worker=? and task=?',(identity,worker,task)).fetchone()
 if not entry or entry[0]!='index.html':raise ValueError('Radio entrypoint identity mismatch')
 assets['index.html']=(identity,entry[1],entry[2])
 key=(worker,task,identity,tuple(sorted(assets.items())))
 if key in _CACHE:return dict(_CACHE[key])
 loaded={};total=0
 def read(path,expected=None):
  nonlocal total
  path=local(path)
  row=assets.get(path)
  if not row:raise FileNotFoundError('Radio publication missing '+path)
  i,h,n=row
  if expected is not None and (not re.fullmatch('[a-f0-9]{64}',str(expected)) or expected!=h):raise ValueError('Radio publication hash mismatch: '+path)
  if path not in loaded:
   if not 0<n<=MAX_FILE or total+n>MAX_TOTAL:raise ValueError('Radio publication dependency budget exceeded')
   raw=catalog.asset(i)[0].read_bytes()
   if len(raw)!=n or hashlib.sha256(raw).hexdigest()!=h:raise ValueError('Radio catalog object is not intact: '+path)
   loaded[path]=raw;total+=n
  return loaded[path]
 def data(path,expected=None):
  value=json.loads(read(path,expected))
  if not isinstance(value,dict):raise ValueError('Radio JSON must be an object: '+path)
  return value
 exp=data('experiment.json')
 if exp.get('schema_version')!=1 or exp.get('worker')!=worker or exp.get('task')!=task:raise ValueError('Radio experiment ownership/schema mismatch')
 for group in ('inputs','sources'):
  refs=exp.get(group)
  if not isinstance(refs,list) or not 1<=len(refs)<=64:raise ValueError('Radio experiment lacks bounded '+group)
  for ref in refs:
   if not isinstance(ref,dict):raise ValueError('Invalid radio provenance reference')
   if not re.fullmatch('[a-f0-9]{64}',str(ref.get('sha256'))):raise ValueError('Radio provenance hash is missing')
   read(local(ref.get('path')),ref['sha256'])
 city_path=local(exp.get('city'));city=data(city_path);city_sha=assets[city_path][1]
 if city.get('schema_version')!=1 or city.get('units')!='m' or city.get('geometry_revision')!='source-vertical-occupancy-v2' or not city.get('buildings'):raise ValueError('Radio city scene is incomplete')
 imagery=city.get('imagery')
 if imagery:read(local(imagery.get('url'),city_path),imagery.get('sha256'))
 for field in ('baseline','candidate'):
  result_path=exp.get(field)
  if field=='candidate' and not result_path:continue
  result=data(local(result_path))
  if result.get('schema_version')!=1 or result.get('geometry_revision')!='source-vertical-occupancy-v2' or result.get('solver',{}).get('geometry_version')!=2 or result.get('city_id')!=city.get('id') or result.get('input_hashes',{}).get('city_file_sha256')!=city_sha:raise ValueError('Radio result is not bound to the displayed city: '+field)
  if not isinstance(result.get('receivers'),list) or not result['receivers'] or not isinstance(result.get('transmitters'),list) or not result['transmitters']:raise ValueError('Radio result lacks sampled devices: '+field)
  def finite(value):return type(value) in (int,float) and math.isfinite(value)
  def position(value):return isinstance(value,list) and len(value)==3 and all(finite(v) for v in value)
  if len(result['receivers'])>256 or len(result['transmitters'])>8:raise ValueError('Radio display device budget exceeded')
  for device in result['receivers']+result['transmitters']:
   if not isinstance(device,dict) or not position(device.get('position_m')):raise ValueError('Invalid radio display coordinates')
  for rx in result['receivers']:
   if rx.get('received_power_dbm') is not None and not finite(rx['received_power_dbm']):raise ValueError('Invalid received power')
   paths=rx.get('paths')
   if not isinstance(paths,list) or len(paths)>65536:raise ValueError('Invalid radio display paths')
   for ray in paths:
    vertices=ray.get('vertices_m') if isinstance(ray,dict) else None
    if not isinstance(vertices,list) or not 2<=len(vertices)<=8 or not all(position(v) for v in vertices):raise ValueError('Invalid radio path vertices')
    if not all(finite(ray.get(k)) for k in ('power_gain_linear','delay_s','loss_db')) or not isinstance(ray.get('interaction_types'),list):raise ValueError('Incomplete radio path display values')
  solver=result.get('solver',{})
  if not finite(solver.get('runtime_s')) or not finite(solver.get('max_depth')) or not finite(result.get('frequency_hz')):raise ValueError('Missing radio display metrics')

 # Resolve only real HTML/module/CSS references, never arbitrary provenance URLs.
 parser=Dependencies();parser.feed(read('index.html').decode());queue=[local(p,'index.html') for p in parser.refs];seen=set()
 while queue:
  path=queue.pop()
  if path in seen:continue
  seen.add(path);raw=read(path)
  if len(seen)>64:raise ValueError('Radio module closure is too large')
  if path.endswith(('.js','.mjs')):
   text=raw.decode();refs=re.findall(r'''(?:\bfrom\s*|\bimport\s*\(\s*|\bimport\s*)["']([^"']+)["']''',text)
   queue.extend(local(p,path) for p in refs)
  elif path.endswith('.css'):
   queue.extend(local(p.strip(' \"\''),path) for p in re.findall(r'url\(([^)]+)\)',raw.decode()) if not p.strip().startswith('data:'))
 # Keep all already-published renderable artifacts in the same task, but require
 # every display dependency above to be complete before exposing the entrypoint.
 manifest={p:i for p,(i,h,n) in assets.items() if pathlib.PurePosixPath(p).suffix.lower() in render_types}
 if len(_CACHE)>=128:_CACHE.pop(next(iter(_CACHE)))
 _CACHE[key]=manifest
 return dict(manifest)

def previous_artifact(catalog,worker,task,render_types):
 for identity,owner in catalog.db.execute("select c.id,c.task from current_artifacts c where c.worker=? and c.path='index.html' and c.task<? order by c.task desc limit 16",(worker,task)):
  try:
   if applies(catalog,worker,owner,'index.html',identity):create_manifest(catalog,worker,owner,identity,render_types);return identity
  except (OSError,ValueError,TypeError,KeyError):continue
 return None
