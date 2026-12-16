#!/usr/bin/env python3
"""Mechanical publication binding only. Never creates research configs, observations or conclusions."""
import argparse,csv,hashlib,io,json,math,os,pathlib,shutil
TOOLS=pathlib.Path(__file__).resolve().parent
JOBS_ROOT=pathlib.Path('/workspace/deliverables')

def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def safe(root,name):
 p=pathlib.PurePosixPath(name)
 if p.is_absolute() or '..' in p.parts:raise ValueError('Unsafe publication path')
 f=root.joinpath(*p.parts)
 if not f.is_file() or any(root.joinpath(*p.parts[:i]).is_symlink() for i in range(1,len(p.parts)+1)) or not f.resolve().is_relative_to(root.resolve()):raise ValueError('Missing/escaped existing file: '+name)
 return f
def atomic(path,data):
 temp=path.with_suffix(path.suffix+'.seal-tmp');temp.write_bytes(data);os.replace(temp,path)
def normalize_checks(root):
 p=root/'checks.csv'
 if not p.is_file():return
 raw=p.read_text();rows=list(csv.reader(io.StringIO(raw)));header=['name','observed','reference','atol','units','source']
 if rows and rows[0]==header:return
 if not rows or any(len(row)!=6 for row in rows):raise ValueError('checks.csv needs the documented six-column header/row structure; preserve real measured values')
 for row in rows:
  try: values=[float(v) for v in row[1:4]]
  except ValueError:raise ValueError('checks.csv has malformed numerical values; operator packager does not invent or alter them')
  if not all(math.isfinite(v) for v in values) or values[2]<0:raise ValueError('checks.csv numerical values/tolerance are invalid')
  safe(root,row[5])
 before=digest(p);atomic(p,(','.join(header)+'\n'+raw).encode());receipt={'path':'checks.csv','before_sha256':before,'after_sha256':digest(p),'scope':'Added the documented CSV header to existing six-column numeric rows; all worker values unchanged.'};atomic(root/'publication-format-receipt.json',(json.dumps(receipt,indent=2)+'\n').encode());return receipt
def seal(root):
 root=root.resolve()
 if root.parent!=JOBS_ROOT.resolve() or not root.name.startswith('job-'):raise ValueError('Seal only this worker owned job folder')
 p=safe(root,'experiment.json');e=json.loads(p.read_text())
 if e.get('worker')!='opencode-05' or e.get('task')!=root.name:raise ValueError('Correct your experiment identity first')
 plan_file=root/'network-plan/plan.json'
 if plan_file.is_file() and isinstance(json.loads(safe(root,'network-plan/plan.json').read_bytes()).get('placement_study'),dict):
  from seal_placement import seal as seal_current_placement
  return seal_current_placement(root,e,safe,normalize_checks)
 for k in ['question','substantive_change','assumptions','limitations','city','baseline','candidate']:
  if not e.get(k):raise ValueError('Worker must supply experiment.'+k)
 city=safe(root,e['city']);city_hash=digest(city);configs={}
 candidates=[f for f in root.rglob('*.json') if f.stat().st_size<=1024**2 and not f.is_symlink() and not str(f.relative_to(root)).startswith(('raw/','vendor/'))]
 by_hash={digest(f):str(f.relative_to(root)) for f in candidates}
 for role in ['baseline','candidate']:
  r=json.loads(safe(root,e[role]).read_text());h=r.get('input_hashes',{})
  if h.get('city_file_sha256')!=city_hash:raise ValueError(role+' source city hash mismatch')
  config=by_hash.get(h.get('config_file_sha256'))
  if not config:raise ValueError('Exact executed config bytes are missing for '+role+'; preserve/reproduce your own config')
  configs[role]=config
 sources=[safe(root,str(f.relative_to(root))) for f in (root/'src').rglob('*') if f.is_file() and f.suffix in ['.py','.sh','.json'] and '__pycache__' not in str(f) and not f.is_symlink()]
 if not any(f.suffix in ['.py','.sh'] for f in sources):raise ValueError('Preserve your actual editable generator/analysis under src; this tool will not write it')
 normalization=normalize_checks(root)
 if (root/'analysis.json').is_file():e['analysis']='analysis.json'
 e['configs']=configs;e['inputs']=[{'path':name,'sha256':digest(safe(root,name))} for name in sorted(set([e['city'],*configs.values()]))];e['sources']=[{'path':str(f.relative_to(root)),'sha256':digest(f)} for f in sorted(sources)];atomic(p,(json.dumps(e,indent=2)+'\n').encode())
 # Raw inputs already exist and match; install maintained local assets, then index last.
 viewer=TOOLS/'viewer'
 for name in ['city-lab.css','city-viewer.js','sha256.js']:
  atomic(root/name,(viewer/name).read_bytes())
 for f in (viewer/'vendor').rglob('*'):
  if f.is_file() and not f.is_symlink():out=root/'vendor'/f.relative_to(viewer/'vendor');out.parent.mkdir(exist_ok=True,parents=True);atomic(out,f.read_bytes())
 scene=json.loads(city.read_text())
 if scene.get('id')=='boston':
  (root/'imagery').mkdir(exist_ok=True);atomic(root/'imagery/boston.jpg',(TOOLS/'data-v2/imagery/boston.jpg').read_bytes())
 atomic(root/'index.html',(viewer/'index.html').read_bytes())
 paths=[f for f in root.rglob('*') if f.is_file() and not f.is_symlink() and '__pycache__' not in str(f) and f.name!='artifact-manifest.json' and not f.name.endswith('.seal-tmp')]
 manifest={'worker':'opencode-05','task':root.name,'mission':'real-city radio propagation research','entrypoint':'index.html','title':e['question'],'artifacts':[{'path':str(f.relative_to(root)),'sha256':digest(f)} for f in sorted(paths)],'publication_tool_scope':'Mechanical byte binding and operator-owned viewer packaging only; research source, configs, data, analysis and conclusions belong to the worker.'};atomic(root/'artifact-manifest.json',(json.dumps(manifest,indent=2)+'\n').encode())
 return {'metadata_normalization':normalization,'task':root.name,'files':len(paths),'configs':configs,'source_files':len(sources),'entrypoint':'index.html','note':'Sealing does not imply independent gate pass, scientific convergence or calibration.'}
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('job',type=pathlib.Path);a=p.parse_args();print(json.dumps(seal(a.job)))
