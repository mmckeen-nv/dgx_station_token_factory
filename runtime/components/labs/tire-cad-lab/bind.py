from pathlib import Path
import json,sys
r=Path(sys.argv[1]);p=r/'artifact-manifest.json';m=json.loads(p.read_bytes());assert m['worker']=='openclaw-06' and m['task']==r.name
m.update(entrypoint='tire-studio.html',title='Airless tire | CAD and contact mechanics')
for n in ['tire-studio.html','tire-engineering/drawing.svg','tire-engineering/front.dxf','tire-engineering/section-AA.dxf','tire-engineering/tire.scad','tire-engineering/tire.stl','tire-engineering/states.json','tire-engineering/receipt.json','tire-engineering/kit.zip']:
 assert (r/n).is_file()
 if not any(a['path']==n for a in m['artifacts']):m['artifacts'].append({'path':n})
tmp=p.with_suffix('.pending');tmp.write_text(json.dumps(m,indent=2));tmp.replace(p)
