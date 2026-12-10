"""Operator-side, cached public-data intake. Never grants agents network access."""
from pathlib import Path
import csv,datetime,hashlib,io,json,math,re,urllib.parse,urllib.request
ROOT=Path(__file__).resolve().parent.parent;DATA=ROOT/'data';DATA.mkdir(exist_ok=True)
# Different scenes have explicit origins/time windows. Never add incompatible vectors.
SCENES={
 'solar':{'center':'500@10','start':'2026-11-03','stop':'2027-11-03','step':'5 d'},
 'earth-moon':{'center':'500@399','start':'2026-11-03','stop':'2026-12-03','step':'3 h'},
 'jupiter':{'center':'500@599','start':'2026-11-03','stop':'2026-11-17','step':'1 h'},
 'saturn':{'center':'500@699','start':'2026-11-03','stop':'2026-12-03','step':'2 h'},
 'mars':{'center':'500@499','start':'2026-11-03','stop':'2026-11-05','step':'10 m'}}
OBJECTS=[
 ('mercury','Mercury','199','planet','solar','Mercury'),('venus','Venus','299','planet','solar','Venus'),
 ('earth','Earth','399','planet','solar','Earth'),('mars','Mars','499','planet','solar','Mars'),
 ('jupiter','Jupiter','599','planet','solar','Jupiter'),('saturn','Saturn','699','planet','solar','Saturn'),
 ('uranus','Uranus','799','planet','solar','Uranus'),('neptune','Neptune','899','planet','solar','Neptune'),
 ('ceres','Ceres','1;','dwarf planet / asteroid','solar','Ceres'),('vesta','Vesta','4;','asteroid','solar','Vesta'),
 ('bennu','Bennu','101955;','asteroid','solar','Bennu'),
 ('halley','1P/Halley','DES=1P;NOFRAG;CAP;','comet','solar','Halley'),
 ('67p','67P/Churyumov–Gerasimenko','DES=67P;NOFRAG;CAP;','comet','solar','Churyumov'),
 ('voyager1','Voyager 1','-31','spacecraft','solar','Voyager 1'),('voyager2','Voyager 2','-32','spacecraft','solar','Voyager 2'),
 ('moon','Moon','301','moon','earth-moon','Moon'),('jwst','JWST','-170','spacecraft','earth-moon','James Webb'),
 ('io','Io','501','moon','jupiter','Io'),('europa','Europa','502','moon','jupiter','Europa'),
 ('ganymede','Ganymede','503','moon','jupiter','Ganymede'),('callisto','Callisto','504','moon','jupiter','Callisto'),
 ('titan','Titan','606','moon','saturn','Titan'),('enceladus','Enceladus','602','moon','saturn','Enceladus'),
 ('phobos','Phobos','401','moon','mars','Phobos'),('deimos','Deimos','402','moon','mars','Deimos')]

def fetch_one(row):
 ident,name,command,kind,scene,expected=row;q=SCENES[scene]
 opts={'COMMAND':command,'MAKE_EPHEM':'YES','OBJ_DATA':'YES','EPHEM_TYPE':'VECTORS','CENTER':q['center'],'START_TIME':q['start'],'STOP_TIME':q['stop'],'STEP_SIZE':q['step'],'OUT_UNITS':'KM-S','REF_PLANE':'FRAME','REF_SYSTEM':'ICRF','VEC_TABLE':'2','CSV_FORMAT':'YES','VEC_CORR':'NONE','TIME_TYPE':'TDB'}
 params={'format':'json',**{k:"'"+v+"'" for k,v in opts.items()}};url='https://ssd.jpl.nasa.gov/api/horizons.api?'+urllib.parse.urlencode(params)
 query_hash=hashlib.sha256(url.encode()).hexdigest();cache=DATA/(ident+'-horizons.json');receipt=DATA/(ident+'-query.json')
 if not cache.exists() or not receipt.exists() or json.loads(receipt.read_text())['query_sha256']!=query_hash:
  raw=urllib.request.urlopen(url,timeout=25).read();cache.write_bytes(raw);receipt.write_text(json.dumps({'url':url,'query_sha256':query_hash,'retrieved_at_utc':datetime.datetime.now(datetime.timezone.utc).isoformat()},indent=2))
 else:raw=cache.read_bytes()
 d=json.loads(raw);text=d.get('result','');target=re.search(r'^Target body name:\s*(.+)$',text,re.M)
 if d.get('error') or '$$SOE' not in text or '$$EOE' not in text or not target or expected.lower() not in target[1].lower():
  raise ValueError('No verified ephemeris for '+name+': '+str(d.get('error') or (target[1] if target else 'missing target/data markers'))[:180])
 vectors=[]
 for r in csv.reader(io.StringIO(text.split('$$SOE')[1].split('$$EOE')[0].strip())):
  v=[float(r[0]),*[float(x) for x in r[2:8]]]
  if len(v)!=7 or not all(math.isfinite(x) for x in v):raise ValueError('Invalid vector row')
  vectors.append(v)
 if len(vectors)<2 or any(b[0]<=a[0] for a,b in zip(vectors,vectors[1:])):raise ValueError('Invalid ephemeris chronology')
 return {'id':ident,'name':name,'category':kind,'scene':scene,'classification':'real_object_ephemeris','target_header':target[1].strip(),'provider':'NASA JPL Horizons','command':command,'center':q['center'],'frame':'ICRF equatorial','timescale':'TDB','units':'km; km/s','columns':['JD_TDB','x','y','z','vx','vy','vz'],'vectors':vectors,'raw_sha256':hashlib.sha256(raw).hexdigest(),'provenance':json.loads(receipt.read_text()),'coverage_jd_tdb':[vectors[0][0],vectors[-1][0]],'outside_coverage':'unavailable; do not extrapolate','realtime':False}

def main():
 results=[];errors=[]
 for row in OBJECTS:
  try:results.append(fetch_one(row));print(row[0]+' '+str(len(results[-1]['vectors']))+' vectors',flush=True)
  except Exception as e:errors.append({'id':row[0],'error':str(e)});print(row[0]+' unavailable: '+str(e),flush=True)
 catalog={'schema_version':1,'status':'staged_not_activated','scenes':SCENES,'objects':results,'unavailable':errors,'important':'Authoritative ephemeris snapshots/predictions are not real-time telemetry. Keep each origin, frame and timescale explicit.'}
 (DATA/'catalog.json').write_text(json.dumps(catalog,separators=(',',':')))
 print(json.dumps({'objects':len(results),'unavailable':errors}),flush=True)
if __name__=='__main__':main()
