from pathlib import Path
import argparse,json,shutil
ROOT=Path(__file__).resolve().parent.parent

def render(output):
 data={'horizons':json.loads((ROOT/'data/catalog.json').read_text()),'satellites':json.loads((ROOT/'data/satellites.json').read_text()),'missions':json.loads((ROOT/'data/missions.json').read_text()),'assets':json.loads((ROOT/'assets/ASSETS.json').read_text())}
 template=(ROOT/'source/space.html').read_text();assert template.count('/*SPACE_DATA*/')==1
 text=template.replace('/*SPACE_DATA*/',json.dumps(data,separators=(',',':'),allow_nan=False).replace('<','\\u003c').replace('\u2028','\\u2028').replace('\u2029','\\u2029'))
 output=Path(output);output.parent.mkdir(parents=True,exist_ok=True);output.write_text(text)
 for f in ['mission.js','mission.css','dynamics.js']:shutil.copy2(ROOT/'source'/f,output.parent/f)
 for dirname in ['assets','vendor']:
  dst=output.parent/dirname;dst.mkdir(exist_ok=True)
  for f in (ROOT/dirname).iterdir():
   if f.is_file() and f.suffix!='.original':shutil.copy2(f,dst/f.name)
 return {'output':str(output),'missions':len(data['missions']['missions']),'texture_count':len(data['assets'])}
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--output',type=Path,default=ROOT/'preview/space.html');a=p.parse_args();print(json.dumps(render(a.output)))
