"""Package the owned staged release only; no live state or credentials are included."""
import json,hashlib,tarfile
from pathlib import Path
R=Path(__file__).resolve().parents[1]
dirs={'source','renderer','data','previews','bindings','worker-kit','adapters','approved','integration','proof','assets','campaigns'}
rootnames={'README.md','ACTIVATION.md','SOURCES.md','POLISH-STATUS.json','bindings.json','PAUSE_WORK','TEST-RESULTS.txt','SPACEFLIGHT-PUBLICATION-CHECK.json','CPU-WORKER-CONTRACT-CHECK.json','REVISION-2-RESULTS.json','REVISION-3-RESULTS.json','TEST-RESULTS-V3.txt'}
files=[]
for p in sorted(R.rglob('*')):
 if not p.is_file() or '__pycache__' in p.parts:continue
 rel=p.relative_to(R)
 if p.is_symlink():raise ValueError('Unexpected symlink')
 if rel.parts[0] not in dirs and str(rel) not in rootnames and str(rel) not in ['host-reference/server.cjs','host-reference/work.js','host-reference/project_work.py']:continue
 files.append((p,str(rel)))
manifest={'schema_version':1,'state':'staged','revision':'engineering-v3','activated':False,'security_excluded':True,'files':[dict(path=rel,bytes=p.stat().st_size,sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p,rel in files]}
(R/'MANIFEST.json').write_text(json.dumps(manifest,indent=2));out=R.parent/'worker-labs-20261104-engineering-v3.tar.gz'
with tarfile.open(out,'w:gz',compresslevel=4) as tf:
 for p,rel in files:tf.add(p,arcname=rel,recursive=False)
 tf.add(R/'MANIFEST.json',arcname='MANIFEST.json')
print(json.dumps({'archive':str(out),'files':len(files),'uncompressed_bytes':sum(x['bytes'] for x in manifest['files']),'archive_bytes':out.stat().st_size,'sha256':hashlib.sha256(out.read_bytes()).hexdigest()}))
