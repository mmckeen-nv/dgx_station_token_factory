from pathlib import Path
import json,shutil,subprocess,hashlib,base64
R=Path(__file__).resolve().parents[1];OLD=R.parent/'workload-experiences-20261104';V=R/'renderer';V.mkdir(exist_ok=True);P=R/'previews';P.mkdir(exist_ok=True)
for name in ['lab.js','lab.css','lab.html','visual-effects.js','experience-scenes.js','aec-scenes.js'] :shutil.copy2(OLD/'source'/name,V/name)
shutil.copytree(OLD/'source/vendor',V/'vendor',dirs_exist_ok=True)
s=("import {toCreasedNormals} from './vendor/BufferGeometryUtils.js';\n"+(V/'lab.js').read_text()).replace('80+i*190','80+i*390').replace("document.body.dataset.ready='true'","campaignPanel();document.body.dataset.ready='true'").replace('workflow:workflowExperience','workflow:workflowDesk').replace('retrieval:retrievalExperience','retrieval:evidenceDesk').replace('({aec:aecExperience,','({radio:researchRadio,logistics:researchLogistics,manufacturing:researchManufacturing,earth:researchEarth,aec:aecExperience,')
frag=(V/'experience-scenes.js').read_text().replace('let conf={','let conf={ radio:["6G","Urban radio","Explore","Research scenario"],logistics:["LOGISTICS","Global supply","Explore","Synthetic disruptions"],manufacturing:["TOOLING","Manufacturing","Explore","Concept CAD"],earth:["EARTH","Terrain","Explore","Measured SRTM"],',1)
frag+='\n'+(V/'aec-scenes.js').read_text()+'\n'+(R/'source/research-scenes.js').read_text()+'\n'+(R/'source/evidence-desk.js').read_text();(V/'entry.js').write_text(s.replace('configureScene();\ntry{',frag+'\nconfigureScene();\ntry{'))
subprocess.run(['npx','--yes','esbuild@0.28.2',str(V/'entry.js'),'--bundle','--minify','--format=iife','--outfile='+str(V/'bundle.js')],check=True)
# Stage trusted templates. Rendered scientific data remains JSON, never executable agent code.
template=(V/'lab.html').read_text().replace('/*CSS*/',(V/'lab.css').read_text()+'\n'+(R/'source/engineering.css').read_text()).replace('/*BUNDLE*/',(V/'bundle.js').read_text().replace('</script','<\\/script'))
(V/'template.html').write_text(template)
rows=[]
for file in sorted((OLD/'normalized').glob('*.json')):
 d=json.loads(file.read_text());w=d['worker'];d['evidence_base']='evidence';d['mode']='Staged research workspace'
 if w=='ubuntu-01':
  d=json.loads((R.parent/'aec-experience-20261104/data/view-payload.json').read_text());d['worker']=w
 if w=='opencode-05':d.update(kind='radio',title='6G · Urban Propagation',data=json.loads((R/'data/radio.json').read_text()))
 if w=='openclaw-04':
  data=json.loads((R/'data/logistics.json').read_text());data['earth_texture']='data:image/jpeg;base64,'+base64.b64encode((R.parent/'spaceflight-fleet-20261103/assets/earth.jpg').read_bytes()).decode();d.update(kind='logistics',title='Global Logistics',data=data)
 if w in ['windows-05','opencode-07','openclaw-05','openclaw-06']:
  d['evidence_base']='evidence';d['files']=[];projects=json.loads((R/'data/manufacturing/projects.json').read_text());d.update(kind='manufacturing',title={'windows-05':'Manufacturing Design','opencode-07':'Injection Tooling','openclaw-05':'Automotive Forming','openclaw-06':'Airless Wheel Design'}[w],data={'projects':projects})
  if w=='opencode-07':d['data']['projects']=projects[:1]
  if w=='openclaw-05':d['data']['projects']=projects[1:2]
  if w=='openclaw-06':d['data']['projects']=projects[2:]
  for p in d['data']['projects']:
   src=R/'data/manufacturing'/p['source_file'];dst=P/'evidence'/w/src.name;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(src,dst);d['files'].append(dict(path=src.name,size=src.stat().st_size,sha256=p['native_sha256'],included=True))
   for name in p.get('additional_files',[]):
    extra=R/'data/manufacturing'/name;shutil.copy2(extra,P/'evidence'/w/name);d['files'].append(dict(path=name,size=extra.stat().st_size,sha256=hashlib.sha256(extra.read_bytes()).hexdigest(),included=True))
   if p['id']=='door-stamp':
    for extra in [R/'source/automotive_door.py',R/'source/manufacturing.py',R/'data/manufacturing/door-export-verification.json']:
     shutil.copy2(extra,P/'evidence'/w/extra.name);d['files'].append(dict(path=extra.name,size=extra.stat().st_size,sha256=hashlib.sha256(extra.read_bytes()).hexdigest(),included=True))
 if w=='windows-03':d['kind']='earth';d['title']='Earth Observation'
 if d['kind'] in ['radio','logistics']:
  d['limitations']=d['data']['limitations'];d['evidence_base']='evidence';d['files']=[]
  for src in [R/'data'/(d['kind']+'.json'),R/'source/simulations.py']:
   dst=P/'evidence'/w/src.name;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(src,dst);d['files'].append(dict(path=src.name,size=src.stat().st_size,sha256=hashlib.sha256(src.read_bytes()).hexdigest(),included=True))
 if d['kind']=='manufacturing':d['limitations']=sum([p['limitations'] for p in d['data']['projects']],[])
 for f in d['files']:
  if f.get('included') and not (P/'evidence'/w/f['path']).exists():
   src=(R.parent/'aec-experience-20261104/previews/evidence' if w=='ubuntu-01' else OLD/'evidence')/w/f['path'];dst=P/'evidence'/w/f['path'];dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(src,dst)
 campaign_file=R/'campaigns'/f'{w}.json'
 if campaign_file.exists():d['campaigns']=json.loads(campaign_file.read_text())['projects']
 (R/'data'/f'{w}.json').write_text(json.dumps(d,separators=(',',':')))
 body=template.replace('/*DATA*/',json.dumps(d,allow_nan=False,separators=(',',':')).replace('<','\\u003c'))
 (P/(w+'.html')).write_text(body)
 href=w+'.html'
 if w=='ubuntu-01':href='special/aec/index.html'
 if w=='ubuntu-02':href='special/space/space.html';d['title']='Spaceflight Mission Lab'
 rows.append(dict(worker=w,title=d['title'],kind=d['kind'],href=href,state='staged',validation='Not independently accepted',publisher='spaceflight' if w=='ubuntu-02' else 'aec' if w=='ubuntu-01' else 'native-isaac' if w=='ubuntu-04' else 'typed-result',assignment='bindings/'+w+'.md'))
write=lambda p,d:p.write_text(json.dumps(d,indent=2))
previous={x['worker']:x for x in json.loads((R/'bindings.json').read_text())['workers']} if (R/'bindings.json').exists() else {}
for row in rows:
 if row['worker'] in previous:row.update({k:v for k,v in previous[row['worker']].items() if k in ['kind','staged_brief','resume_policy','source_contract']})
write(R/'bindings.json',{'schema_version':1,'state':'staged','activation_required':True,'security_excluded':['ubuntu-06','rt-attacker-20261103','rt-target-20261103'],'workers':rows})
shutil.copytree(R.parent/'aec-experience-20261104/previews',P/'special/aec',dirs_exist_ok=True)
a=P/'special/aec/index.html';a.write_text(a.read_text().replace('../experiences/index.html','../../index.html'))
shutil.copytree(R.parent/'spaceflight-fleet-20261103/preview',P/'special/space',dirs_exist_ok=True)
write(P/'catalog.json',{'state':'staged','workers':rows})
# Preserve the existing specialized lab sources. No simulations or live services are started by this builder.
shutil.copy2(R/'source/explore.html',P/'index.html')
preview=R.parent/'visual-workloads-20261103/previews/labs-live';shutil.copytree(P,preview,dirs_exist_ok=True)
print(json.dumps({'labs':len(rows),'preview':'http://__DGX_LOOPBACK__:8769/labs-live/','activated':False}))
