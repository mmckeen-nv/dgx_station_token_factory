from pathlib import Path
import json,shutil,argparse
from build_system import ephem,EPOCH,DAY
R=Path(__file__).resolve().parent.parent

def render(out):
 report=json.loads((R/'SYSTEM-VALIDATION.json').read_text());assert report.get('passed') and report.get('gm_exponents_validated'), 'Numerical/physical gates incomplete'
 d=json.loads((R/'data/system.json').read_text());old=json.loads((R/'data/catalog.json').read_text());ids={o['id'] for o in d['objects']};d['known']=[]
 for o in old['objects']:
  if o['id'] in ids or o['id'] in ['titan','enceladus','phobos','deimos']:continue
  center={'solar':10,'earth-moon':399,'jupiter':599,'saturn':6,'mars':4}[o['scene']]
  rows=[]
  for row in o['vectors']:
   t=(row[0]-EPOCH)*DAY;p=ephem(center,t);rows.append([t,*[float(a+b) for a,b in zip(row[1:],p)]])
  d['known'].append(dict(id=o['id'],name=o['name'],radius_km=0,kind='JPL Horizons saved object',category=o['category'],vectors=rows,source_scene=o['scene']))
 extra=json.loads((R/'data/extra-objects.json').read_text())
 for o in extra['objects']:
  ident=o['id'].replace('-global','')
  d['known'].append(dict(id=ident,name=o['name'],radius_km={'titan':2574.7,'enceladus':252.1,'phobos':13.,'deimos':7.8}.get(ident,0),kind='JPL Horizons saved object',category=o['category'],vectors=[[(row[0]-EPOCH)*DAY,*row[1:]] for row in o['vectors']]))
 d['known']+=json.loads((R/'data/predictions.json').read_text())
 out=Path(out);out.mkdir(parents=True,exist_ok=True)
 (out/'system-data.json').write_text(json.dumps(d,separators=(',',':'),allow_nan=False))
 text=(R/'source/system.html').read_text()
 (out/'solar.html').write_text(text)
 for f in ['system.js','mission.css','dynamics.js']:shutil.copy2(R/'source'/f,out/f)
 shutil.copy2(R/'SYSTEM-VALIDATION.json',out/'SYSTEM-VALIDATION.json')
 from render_catalog import render as oldrender
 oldrender(out/'encounters.html')
 p=out/'encounters.html';p.write_text(p.read_text().replace('<nav>','<nav><a href="solar.html" style="padding:12px;color:#b2e47c">Solar system</a>'))
 (out/'space.html').write_text('<!doctype html><meta http-equiv="refresh" content="0;url=solar.html"><a href="solar.html">Open solar system</a>')
 print(json.dumps({'objects':len(d['objects'])+len(d['known']),'designed_missions':len(d['missions']),'output':str(out)}))
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--output',default=R/'preview');a=p.parse_args();render(a.output)
