"""Operator-side bounded public-data acquisition; never runs inside agent network."""
import concurrent.futures,datetime,hashlib,json,math,random,subprocess,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parent
RELEASE='2026-11-18.0'
CITIES=[('boston','Boston',-71.062,42.358),('chicago','Chicago',-87.629,41.883),('seattle','Seattle',-122.336,47.608),('helsinki','Helsinki',24.948,60.169),('berlin','Berlin',13.405,52.52),('rotterdam','Rotterdam',4.479,51.922),('singapore','Singapore',103.851,1.285),('tokyo','Tokyo',139.767,35.681),('vancouver','Vancouver',-123.117,49.283),('denver','Denver',-104.99,39.739)]
selected=random.Random(20261119).sample(CITIES,6)
records=[]
for key,name,lon,lat in selected:
 dx=500/(111320*math.cos(math.radians(lat)));dy=500/111320
 records.append({'id':key,'name':name,'origin':{'lon':lon,'lat':lat},'bbox':[lon-dx,lat-dy,lon+dx,lat+dy],'side_m':1000})
(ROOT/'selection.json').write_text(json.dumps({'seed':20261119,'method':'Uniform six-city sample from ten-city registry; one 1km bounding box per city','release':RELEASE,'cities':records},indent=2))
def acquire(city):
 folder=ROOT/'raw'/city['id'];folder.mkdir(parents=True,exist_ok=True)
 outcomes=[]
 for kind in ('building','building_part','segment'):
  output=folder/(kind+'.geojson')
  command=[str(Path(sys.executable).parent/'overturemaps'),'download','--bbox='+','.join(map(str,city['bbox'])),'--release',RELEASE,'--connect_timeout','15','--request_timeout','60','-f','geojson','--type',kind,'-o',str(output)]
  started=time.monotonic()
  p=subprocess.run(command,capture_output=True,text=True,timeout=240)
  if p.returncode:raise RuntimeError(city['id']+'/'+kind+': '+p.stderr[-1800:])
  raw=output.read_bytes();data=json.loads(raw)
  outcomes.append({'type':kind,'file':str(output.relative_to(ROOT)),'bytes':len(raw),'features':len(data['features']),'sha256':hashlib.sha256(raw).hexdigest(),'duration_s':round(time.monotonic()-started,2)})
 print(json.dumps({'city':city['id'],'downloads':outcomes}),flush=True)
 return {'city':city,'downloads':outcomes}
with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
 futures=[pool.submit(acquire,c) for c in records]
 for f in concurrent.futures.as_completed(futures):
  try:records_out=f.result();(ROOT/(records_out['city']['id']+'-receipt.json')).write_text(json.dumps({'retrieved_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'release':RELEASE,**records_out},indent=2))
  except Exception as e:print(type(e).__name__+': '+str(e),flush=True)
