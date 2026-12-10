"""Immutable, offline-only render bundles from already published artifacts.
No workspace reads, executing agent code, same-origin privileges or external assets.
"""
import hashlib,json,pathlib,re,urllib.parse,mimetypes
from functools import lru_cache
import aec_render_bundle
import radio_render_bundle
RENDER_TYPES={'.html':'text/html; charset=utf-8','.js':'text/javascript','.mjs':'text/javascript','.css':'text/css','.json':'application/json','.csv':'text/plain','.tsv':'text/plain','.jsonl':'text/plain','.svg':'image/svg+xml','.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg','.webp':'image/webp','.glb':'model/gltf-binary','.gltf':'model/gltf+json','.bin':'application/octet-stream','.obj':'text/plain','.stl':'application/octet-stream','.mtl':'text/plain','.woff2':'font/woff2','.dxf':'application/octet-stream','.txt':'text/plain','.md':'text/plain'}
def clean_path(value):
 if not value or '\\' in value or '\x00' in value:raise ValueError('Invalid publication path')
 p=pathlib.PurePosixPath(value)
 if p.is_absolute() or any(x in ('..','.') or x.startswith('.') for x in value.split('/')):raise ValueError('Invalid publication path')
 return str(p)
def table(catalog):
 catalog.db.execute('CREATE TABLE IF NOT EXISTS render_bundles(id TEXT PRIMARY KEY,worker TEXT,task TEXT,manifest TEXT)')
def create(catalog,artifact_id):
 row=catalog.db.execute('select worker,task,path,kind from artifacts where id=?',(artifact_id,)).fetchone()
 if not row or row[3]!='html' or row[0]=='ubuntu-06':raise FileNotFoundError('No lab view')
 worker,task,entry,_=row;clean_path(entry)
 aec=aec_render_bundle.applies(catalog,worker,task,entry)
 radio=radio_render_bundle.applies(catalog,worker,task,entry,artifact_id)
 if radio:
  try:manifest=radio_render_bundle.create_manifest(catalog,worker,task,artifact_id,RENDER_TYPES)
  except (OSError,ValueError,TypeError,KeyError) as error:
   previous=radio_render_bundle.previous_artifact(catalog,worker,task,RENDER_TYPES)
   if previous:return create(catalog,previous)
   raise FileNotFoundError('No complete radio city publication is available') from error
 elif aec:
  table(catalog);aec_render_bundle.table(catalog)
  try:manifest=aec_render_bundle.create_manifest(catalog,worker,task,artifact_id,RENDER_TYPES)
  except (ValueError,FileNotFoundError,UnicodeError) as error:
   previous=aec_render_bundle.previous(catalog,worker,task,entry,RENDER_TYPES)
   if previous:return '/api/lab-view/'+previous+'/'+urllib.parse.quote(entry,safe='/')
   raise FileNotFoundError('No complete AEC publication is available') from error
 else:
  assets=catalog.db.execute('select c.path,c.id from current_artifacts c where c.worker=? and c.task=?',(worker,task)).fetchall()
  manifest={clean_path(p):i for p,i in assets if pathlib.PurePosixPath(p).suffix.lower() in RENDER_TYPES}
 manifest[entry]=artifact_id
 raw=json.dumps(manifest,sort_keys=True,separators=(',',':'));identity=hashlib.sha256((worker+'\0'+task+'\0'+raw).encode()).hexdigest()
 table(catalog)
 # Existing immutable bundles are a read-only operation, even while VM exports write.
 if (not catalog.db.execute('select 1 from render_bundles where id=?',(identity,)).fetchone()
     or (aec and aec_render_bundle.head(catalog,worker,task,entry)!=identity)):
  with catalog.db:
   catalog.db.execute('BEGIN IMMEDIATE')
   catalog.db.execute('insert or ignore into render_bundles values(?,?,?,?)',(identity,worker,task,raw))
   if aec:aec_render_bundle.remember(catalog,worker,task,entry,identity)
 return '/api/lab-view/'+identity+'/'+urllib.parse.quote(entry,safe='/')
@lru_cache(maxsize=3)
def aec_assets(catalog,bundle):
 row=catalog.db.execute("select manifest from render_bundles where id=? and worker='ubuntu-01'",(bundle,)).fetchone()
 if not row:raise FileNotFoundError()
 return json.loads(row[0])

def resolve(catalog,bundle,path):
 if not re.fullmatch('[a-f0-9]{64}',bundle):raise FileNotFoundError()
 path=clean_path(urllib.parse.unquote(path));table(catalog)
 row=catalog.db.execute('select worker from render_bundles where id=?',(bundle,)).fetchone()
 if not row or row[0]=='ubuntu-06':raise FileNotFoundError()
 if row[0]=='ubuntu-01':
  identity=aec_assets(catalog,bundle).get(path)
 else:
  manifest=catalog.db.execute('select manifest from render_bundles where id=?',(bundle,)).fetchone()[0]
  identity=json.loads(manifest).get(path)
 if not identity:raise FileNotFoundError()
 file,name,size,kind=catalog.asset(identity)
 return file,name,size,kind,RENDER_TYPES[pathlib.PurePosixPath(path).suffix.lower()]
def policy(host,bundle):
 # Dashboard forwards its validated host; a raw header can never add CSP directives.
 if not re.fullmatch(r'(?:localhost|[a-zA-Z0-9.-]+)(?::\d{1,5})?',host):raise ValueError('Invalid host')
 base='http://'+host+'/api/lab-view/'+bundle+'/'
 return "sandbox allow-scripts; default-src 'none'; base-uri 'none'; script-src 'unsafe-inline' "+base+"; style-src 'unsafe-inline' "+base+"; connect-src "+base+"; img-src data: blob: "+base+"; font-src data: "+base+"; worker-src blob:; object-src 'none'; frame-src 'none'; form-action 'none'; frame-ancestors 'self'"
