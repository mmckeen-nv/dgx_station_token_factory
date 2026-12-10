"""Reconstruct verified native STL bytes for the existing immutable download API."""
import base64,hashlib,json,os,re,zlib
from pathlib import Path

MAX_RAW=64*1024**2
MAX_COMPRESSED=32*1024**2
def sha(raw):return hashlib.sha256(raw).hexdigest()
def inside(root,relative,pattern):
 if not isinstance(relative,str) or not re.fullmatch(pattern,relative):raise ValueError('Invalid scoped artifact path')
 p=root/relative
 if p.is_symlink() or not p.resolve().is_relative_to(root.resolve()):raise ValueError('Indirect artifact path')
 return p
def read_envelope(root,row):
 path=inside(root,row['package'],r'operator-presentation/mesh-packages/[a-f0-9]{64}\.json')
 if path.stat().st_size>8*1024**2:raise ValueError('Envelope too large')
 env=json.loads(path.read_bytes())
 if env.get('schema')!='worker-mesh-gzip-v1' or env.get('encoding')!='gzip+base64':raise ValueError('Unexpected envelope schema')
 size=env.get('raw_bytes');packed_size=env.get('gzip_bytes')
 if type(size)!=int or not 84<=size<=MAX_RAW or type(packed_size)!=int or not 1<=packed_size<=MAX_COMPRESSED:raise ValueError('Mesh bounds invalid')
 if size!=row['bytes'] or env.get('raw_sha256')!=row['sha256']:raise ValueError('Envelope/source identity mismatch')
 def decode(payload,length):
  if type(length)!=int or not 1<=length<=6*1024**2 or not isinstance(payload,str) or len(payload)!=4*((length+2)//3):raise ValueError('Compressed chunk bound invalid')
  b=base64.b64decode(payload,validate=True)
  if len(b)!=length:raise ValueError('Compressed chunk length mismatch')
  return b
 if 'chunks' in env:
  chunks=env['chunks']
  if not isinstance(chunks,list) or not 1<=len(chunks)<=8 or sum(c.get('bytes',0) for c in chunks)!=packed_size:raise ValueError('Chunk manifest bounds invalid')
  parts=[]
  for c in chunks:
   p=inside(root,c['path'],r'operator-presentation/mesh-packages/[a-f0-9]{64}-[0-7]\.json')
   if p.stat().st_size>8*1024**2 or c['bytes']>4*1024**2:raise ValueError('Chunk transport bound invalid')
   part=decode(json.loads(p.read_bytes())['payload'],c['bytes'])
   if sha(part)!=c['sha256']:raise ValueError('Chunk hash mismatch')
   parts.append(part)
  packed=b''.join(parts)
 else:packed=decode(env['payload'],packed_size)
 if len(packed)!=packed_size or sha(packed)!=env.get('gzip_sha256'):raise ValueError('Compressed mesh hash mismatch')
 decoder=zlib.decompressobj(16+zlib.MAX_WBITS)
 raw=decoder.decompress(packed,size+1)
 if len(raw)!=size or decoder.unconsumed_tail or not decoder.eof or decoder.unused_data or sha(raw)!=row['sha256']:raise ValueError('Original mesh size/hash mismatch')
 return raw

def materialize(root,receipt,backup):
 if receipt.get('worker')!='windows-05' or receipt.get('status')!='installed' or not receipt.get('source_files_unchanged'):raise ValueError('No verified native release')
 manifest=receipt['manifest']
 chosen=[manifest['current']['stl'],'data/part_tooling_plate_candidate_hex_0.5mm_2026-11-19.stl','data/part_tooling_plate_baseline_fresh_2026-11-18.stl']
 out=[]
 for name in dict.fromkeys(chosen):
  row=manifest['meshes'][name]
  if row.get('state')!='published' or type(row.get('bytes'))!=int or not 84<=row['bytes']<=MAX_RAW or not re.fullmatch(r'[a-f0-9]{64}',row.get('sha256','')):raise ValueError('Unverified source')
  path=inside(root,name,r'data/[A-Za-z0-9_.-]+\.stl')
  raw=read_envelope(root,row) if row.get('package') else path.read_bytes()
  if len(raw)!=row['bytes'] or sha(raw)!=row['sha256']:raise ValueError('Source identity mismatch')
  previous=path.read_bytes() if path.exists() else None
  if previous!=raw:
   if previous is not None:
    before=backup/(sha(previous)+'.stl');backup.mkdir(parents=True,exist_ok=True)
    if not before.exists():before.write_bytes(previous)
   if (path.read_bytes() if path.exists() else None)!=previous:raise ValueError('Mirror changed during reconstruction')
   temporary=path.with_name(path.name+'.verified-native-pending');temporary.write_bytes(raw);os.replace(temporary,path)
  out.append({'path':name,'bytes':len(raw),'sha256':sha(raw),'lossless_reconstruction':True})
 return out

# Automatic follow-through accepts only a completed, currently selected native
# publication. Reconstruction happens outside the catalog lock, in a private
# staging directory, never over a worker CAD file or the mirrored workspace.
WORKER='windows-05'
TASK='job-000000'
RECEIPT='operator-presentation/current-viewer-publication.json'
HASH=re.compile(r'[a-f0-9]{64}\Z')
PACKAGE=re.compile(r'operator-presentation/mesh-packages/[a-f0-9]{64}(?:-[0-7])?\.json\Z')

def initialize(db):
 db.executescript('''CREATE TABLE IF NOT EXISTS manufacturing_download_state(worker TEXT PRIMARY KEY,state TEXT);
CREATE TABLE IF NOT EXISTS manufacturing_retired_packages(path TEXT PRIMARY KEY,sha256 TEXT,id TEXT);
CREATE TABLE IF NOT EXISTS manufacturing_download_history(receipt_id TEXT PRIMARY KEY,state TEXT,retired TEXT);''')

def skip_retired(catalog,worker,task,path):
 """Only prior receipt-owned operator packages are excluded from mirror rescans."""
 return ((worker,task)==(WORKER,TASK) and PACKAGE.fullmatch(path) is not None and
  catalog.db.execute('SELECT 1 FROM manufacturing_retired_packages WHERE path=?',(path,)).fetchone() is not None)

def relative(name):
 if not isinstance(name,str) or len(name)>512 or not re.fullmatch(r'[A-Za-z0-9_/-][A-Za-z0-9_./-]*',name) or any(p.startswith('.') or not p for p in name.split('/')) or name.startswith('/'):
  raise ValueError('Invalid publication path')
 return name

def current(catalog,names):
 with catalog.lock:
  return {name:catalog.db.execute('SELECT a.id,a.sha256,a.size,a.mtime_ns FROM current_artifacts c JOIN artifacts a ON a.id=c.id WHERE c.worker=? AND c.task=? AND c.path=?',(WORKER,TASK,name)).fetchone() for name in names}

def object_bytes(catalog,row,limit):
 if not row or not HASH.fullmatch(row[1]) or type(row[2])!=int or not 0<row[2]<=limit:raise ValueError('Publication object exceeds bounds or is missing')
 p=catalog.store/'objects'/row[1]
 if p.is_symlink() or p.stat().st_size!=row[2]:raise ValueError('Invalid immutable object')
 raw=p.read_bytes()
 if len(raw)!=row[2] or sha(raw)!=row[1]:raise ValueError('Immutable object identity mismatch')
 return raw

def selection(receipt,index):
 if receipt.get('schema')!='worker-viewer-publication-v1' or receipt.get('worker')!=WORKER or receipt.get('task')!=TASK or receipt.get('no_geometry_or_results_changed') is not True:
  raise ValueError('No completed scoped viewer publication')
 if not HASH.fullmatch(receipt.get('source_index_sha256','')) or sha(index)!=receipt.get('index_sha256'):raise ValueError('Current viewer identity mismatch')
 manifest=receipt['manifest'];text=index.decode('utf-8-sig');marker='const publication='
 embedded,_=json.JSONDecoder().raw_decode(text[text.index(marker)+len(marker):])
 if embedded!=manifest:raise ValueError('Receipt does not describe the current viewer')
 chosen={}
 for key in ('current','baseline'):
  item=manifest.get(key)
  if item is None:
   if key=='current':raise ValueError('No explicit current mesh')
   continue
  name=relative(item['stl']);row=manifest['meshes'][name]
  if not name.lower().endswith('.stl') or row.get('state')!='published' or type(row.get('bytes'))!=int or not 84<=row['bytes']<=MAX_RAW or not HASH.fullmatch(row.get('sha256','')):
   raise ValueError('Unverified selected original mesh')
  if item.get('source_sha256')!=row['sha256'] or receipt['sources'].get(name)!=row['sha256']:raise ValueError('Native source identity mismatch')
  if name in chosen and chosen[name]!=row:raise ValueError('Ambiguous selected mesh')
  chosen[name]=row
 published={}
 entries=receipt.get('published')
 if not isinstance(entries,list) or not 1<=len(entries)<=32:raise ValueError('Publication closure exceeds bounds')
 for row in entries:
  name=relative(row['path'])
  if name in published or type(row.get('bytes'))!=int or not 0<row['bytes']<=8*1024**2 or not HASH.fullmatch(row.get('sha256','')):raise ValueError('Invalid published dependency')
  published[name]=row
 if sum(row['bytes'] for row in published.values())>96*1024**2:raise ValueError('Publication closure exceeds byte budget')
 for name,row in chosen.items():
  source=row.get('package',name)
  if source not in published:raise ValueError('Selected mesh has not been published')
  if not row.get('package') and (published[source]['sha256'],published[source]['bytes'])!=(row['sha256'],row['bytes']):raise ValueError('Original mesh publication mismatch')
 return chosen,published

def maintain(catalog):
 """Complete original downloads for the current Windows05 native receipt only."""
 import tempfile,time
 initial=current(catalog,[RECEIPT,'index.html'])
 if not initial[RECEIPT]:return None
 cache=getattr(catalog,'_manufacturing_download_cache',None)
 if cache and initial==cache['initial'] and current(catalog,cache['downloads'])==cache['downloads']:return cache['receipt']
 receipt=json.loads(object_bytes(catalog,initial[RECEIPT],2*1024**2))
 index=object_bytes(catalog,initial['index.html'],8*1024**2)
 chosen,published=selection(receipt,index)
 with catalog.lock,catalog.db:
  # A future explicit comparison may select a prior package again. Only the
  # matching new receipt/index can release its exact dependency for rescan.
  if current(catalog,initial)!=initial:raise ValueError('Viewer publication changed during validation')
  catalog.db.executemany('DELETE FROM manufacturing_retired_packages WHERE path=? AND sha256=?',[(name,row['sha256']) for name,row in published.items() if PACKAGE.fullmatch(name)])
  previous_row=catalog.db.execute('SELECT state FROM manufacturing_download_state WHERE worker=?',(WORKER,)).fetchone()
 previous=json.loads(previous_row[0]) if previous_row else {'packages':{},'owned_downloads':{}}
 snapshot=current(catalog,set(published)|set(chosen)|set(previous['packages'])|set(previous['owned_downloads'])|{RECEIPT,'index.html'})
 if any(snapshot[name]!=row for name,row in initial.items()):raise ValueError('Viewer publication changed during validation')
 for name,row in published.items():
  stored=snapshot[name]
  if not stored or (stored[1],stored[2])!=(row['sha256'],row['bytes']):raise ValueError('Current publication dependency is incomplete: '+name)
 # A later native upload takes precedence over this receipt. An older original
 # can be superseded by the explicitly completed selection, including reuse of
 # the same path. Its timestamp joins the final CAS so an intervening same-hash
 # upload also invalidates this snapshot.
 for name,row in chosen.items():
  if snapshot[name] and (snapshot[name][1],snapshot[name][2])!=(row['sha256'],row['bytes']) and snapshot[name][3]>initial[RECEIPT][3] and list(snapshot[name])!=previous['owned_downloads'].get(name):raise ValueError('A newer original mesh is already published: '+name)
 output=[]
 with tempfile.TemporaryDirectory(prefix='manufacturing-download-',dir=catalog.store) as temporary:
  stage=Path(temporary)
  for name,row in published.items():
   raw=object_bytes(catalog,snapshot[name],8*1024**2)
   p=stage/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw)
  for name,row in chosen.items():
   if row.get('package'):
    envelope=inside(stage,row['package'],r'operator-presentation/mesh-packages/[a-f0-9]{64}\.json')
    env=json.loads(envelope.read_bytes())
    if env.get('source_path')!=name or envelope.stem!=row['sha256']:raise ValueError('Package refers to another native source')
    if any(c.get('path') not in published for c in env.get('chunks',[])):raise ValueError('Mesh package chunk is unpublished')
    raw=read_envelope(stage,row)
   else:raw=(stage/name).read_bytes()
   if len(raw)!=row['bytes'] or sha(raw)!=row['sha256']:raise ValueError('Original mesh identity mismatch')
   p=stage/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw)
   output.append({'path':name,'bytes':len(raw),'sha256':row['sha256']})
  with catalog.lock,catalog.db:
   catalog.db.execute('BEGIN IMMEDIATE')
   if current(catalog,snapshot)!=snapshot:raise ValueError('Publication changed before original download commit')
   if catalog.db.execute('SELECT state FROM manufacturing_download_state WHERE worker=?',(WORKER,)).fetchone()!=previous_row:raise ValueError('Another materializer advanced the publication')
   retired=[]
   for name,row in previous['packages'].items():
    if name in published or snapshot[name] and list(snapshot[name])!=row:continue
    if not PACKAGE.fullmatch(name):raise ValueError('Invalid package ownership record')
    if snapshot[name]:
     retired.append({'path':name,'id':row[0],'sha256':row[1],'bytes':row[2],'kind':'operator-package'})
     catalog.db.execute('DELETE FROM current_artifacts WHERE worker=? AND task=? AND path=? AND id=?',(WORKER,TASK,name,row[0]))
    catalog.db.execute('INSERT OR REPLACE INTO manufacturing_retired_packages VALUES(?,?,?)',(name,row[1],row[0]))
   for name,row in previous['owned_downloads'].items():
    if name not in chosen and snapshot[name] and list(snapshot[name])==row:
     retired.append({'path':name,'id':row[0],'sha256':row[1],'bytes':row[2],'kind':'reconstructed-original'})
     catalog.db.execute('DELETE FROM current_artifacts WHERE worker=? AND task=? AND path=? AND id=?',(WORKER,TASK,name,row[0]))
   usage={}
   for item in output:
    existing=snapshot[item['path']]
    # Preserve an already verified original's mtime. Re-publishing it from a
    # temporary copy would fight the next ordinary mirror scan indefinitely.
    if not existing or (existing[1],existing[2])!=(item['sha256'],item['bytes']):catalog.publish(WORKER,TASK,stage,stage/item['path'],quota_usage=usage)
   observed=current(catalog,chosen)
   for item in output:
    row=observed[item['path']]
    if not row or (row[1],row[2])!=(item['sha256'],item['bytes']):raise ValueError('Original download publication did not complete')
    item['id']=row[0];item['download_url']='/api/artifacts/'+row[0]
   state={'receipt_id':initial[RECEIPT][0],'index_id':initial['index.html'][0],
    'packages':{name:list(snapshot[name]) for name in published if PACKAGE.fullmatch(name)},
    'owned_downloads':{name:list(observed[name]) for name,row in chosen.items() if row.get('package') and (snapshot[name] is None or list(snapshot[name])==previous['owned_downloads'].get(name))}}
   state_json=json.dumps(state,sort_keys=True)
   catalog.db.execute('INSERT OR REPLACE INTO manufacturing_download_history VALUES(?,?,?)',(initial[RECEIPT][0],state_json,json.dumps(retired,sort_keys=True)))
   catalog.db.execute('INSERT OR REPLACE INTO manufacturing_download_state VALUES(?,?)',(WORKER,state_json))
 result={'schema':'host-original-downloads-v1','at':time.time(),'worker':WORKER,'task':TASK,'publication_receipt_id':initial[RECEIPT][0],'index_id':initial['index.html'][0],'downloads':output,'retired_current_pointers':retired,'native_files_changed':False,'geometry_changed':False,'immutable_history_deleted':False}
 folder=catalog.store/'manufacturing-download-receipts';folder.mkdir(exist_ok=True)
 destination=folder/(initial[RECEIPT][0]+'.json');pending=destination.with_suffix('.pending')
 with pending.open('w') as f:json.dump(result,f,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
 os.replace(pending,destination)
 catalog._manufacturing_download_cache={'initial':initial,'downloads':observed,'receipt':result}
 return result

if __name__=='__main__':
 import sys,time
 root=Path('__DGX_LINUX_HOME__/work/windows-fleet-20261030/workers/windows-05/workspace/deliverables/job-000000')
 receipt=json.loads((root/'operator-presentation/manufacturing-current-release.json').read_text())
 result=materialize(root,receipt,Path('__DGX_LINUX_HOME__/work/manufacturing-viewer-csp-20261119/download-backups'))
 sys.path.insert(0,'__DGX_LINUX_HOME__/work/fleet-project-work-20261027')
 from artifact_service import Catalog
 c=Catalog('__DGX_LINUX_HOME__/work/autonomous-fleet-20261027','__DGX_LINUX_HOME__/work/fleet-project-work-20261027/published')
 c.db.execute('pragma busy_timeout=3000')
 with c.lock,c.db:
  c.db.execute('BEGIN IMMEDIATE');usage={}
  for item in result:c.publish('windows-05','job-000000',root,root/item['path'],quota_usage=usage)
  for item in result:
   row=c.db.execute('SELECT a.id,a.sha256,a.size FROM artifacts a JOIN current_artifacts x ON x.id=a.id WHERE x.worker=? AND x.task=? AND x.path=?',('windows-05','job-000000',item['path'])).fetchone()
   if not row or row[1]!=item['sha256'] or row[2]!=item['bytes']:raise ValueError('Canonical download identity mismatch')
   item['download_url']='/api/artifacts/'+row[0]
 print(json.dumps({'at':time.time(),'worker':'windows-05','downloads':result,'csp_changed':False,'native_geometry_changed':False},indent=2))
