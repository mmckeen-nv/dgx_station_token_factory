from pathlib import Path
import hashlib,json,tarfile,datetime
R=Path(__file__).resolve().parent.parent
EXCLUDED={'.DS_Store','MANIFEST.json','STAGING-RECEIPT.json','PACKAGE-RECEIPT.json'}
files=[p for p in R.rglob('*') if p.is_file() and p.name not in EXCLUDED and '__pycache__' not in p.parts and not p.name.endswith(('.pyc','.log','.tar.gz','.lock','.tmp'))]
manifest={'created_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'stage':'paused','paths':{str(p.relative_to(R)):{'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in sorted(files)}}
(R/'MANIFEST.json').write_text(json.dumps(manifest,indent=2));archive=R.parent/'spaceflight-fleet-20261103.tar.gz'
with tarfile.open(archive,'w:gz',compresslevel=3) as tar:
 for p in files+[R/'MANIFEST.json']:tar.add(p,arcname=str(p.relative_to(R)),recursive=False)
receipt={'archive':str(archive),'bytes':archive.stat().st_size,'sha256':hashlib.sha256(archive.read_bytes()).hexdigest(),'files':len(files),'workloads_resumed':False}
(R/'PACKAGE-RECEIPT.json').write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt))
