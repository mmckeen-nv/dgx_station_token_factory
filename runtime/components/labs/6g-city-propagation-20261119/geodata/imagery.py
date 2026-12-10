"""Bounded, attributed official Boston orthophoto layer; not RF material evidence."""
import concurrent.futures,hashlib,io,json,math,urllib.request
from pathlib import Path
import numpy as np
from PIL import Image
from pyproj import CRS,Transformer
ROOT=Path(__file__).resolve().parent;DATA=ROOT.parent/'data';RAW=ROOT/'raw'/'boston-imagery';RAW.mkdir(exist_ok=True);OUT=DATA/'imagery';OUT.mkdir(exist_ok=True)
city=json.loads((DATA/'boston.json').read_text());p=CRS.from_proj4(city['proj']);back=Transformer.from_crs(p,4326,always_xy=True)
n=1024;axis=np.linspace(-650,650,n);xx,yy=np.meshgrid(axis,axis[::-1]);lon,lat=back.transform(xx,yy);z=16;px=(lon+180)/360*2**z*256-.5;py=(1-np.arcsinh(np.tan(np.radians(lat)))/np.pi)/2*2**z*256-.5
x0,x1=int(np.floor(px.min()/256)),int(np.floor(px.max()/256));y0,y1=int(np.floor(py.min()/256)),int(np.floor(py.max()/256));mosaic=Image.new('RGB',((x1-x0+1)*256,(y1-y0+1)*256));receipts=[]
base='https://tiles.arcgis.com/tiles/hGdibHYSPO59RG1h/arcgis/rest/services/Massachusetts_Aerial_Imagery_2025/MapServer/tile'
def get(tile):
 x,y=tile;url=f'{base}/{z}/{y}/{x}';path=RAW/f'{z}-{x}-{y}.jpg'
 if not path.exists():
  with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'TokenFactoryCityPropagationResearch/1.0'}),timeout=40) as r:raw=r.read()
  Image.open(io.BytesIO(raw)).verify();path.write_bytes(raw)
 raw=path.read_bytes();return x,y,raw,url
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
 for x,y,raw,url in pool.map(get,[(x,y) for x in range(x0,x1+1) for y in range(y0,y1+1)]):
  mosaic.paste(Image.open(io.BytesIO(raw)).convert('RGB'),((x-x0)*256,(y-y0)*256));receipts.append({'url':url,'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)})
a=np.asarray(mosaic);u=np.clip(np.rint(px-x0*256).astype(int),0,a.shape[1]-1);v=np.clip(np.rint(py-y0*256).astype(int),0,a.shape[0]-1)
Image.fromarray(a[v,u]).save(OUT/'boston.jpg',quality=92)
city['imagery']={'url':'imagery/boston.jpg','bounds':[-650,-650,650,650],'crs':'same local AEQD as geometry','year':2025,'source':'MassGIS (Bureau of Geographic Information), Commonwealth of Massachusetts EOTSS','source_url':'https://www.mass.gov/info-details/massgis-data-2025-aerial-imagery','license':'Public domain / no restrictions','note':'Official orthophoto reprojected for context; imagery is not used to infer RF material properties','sha256':hashlib.sha256((OUT/'boston.jpg').read_bytes()).hexdigest()}
(DATA/'boston.json').write_text(json.dumps(city,separators=(',',':'),ensure_ascii=False));(RAW/'sources.json').write_text(json.dumps(receipts,indent=2))
manifest=json.loads((DATA/'cities.json').read_text())
for c in manifest['cities']:
 raw=(DATA/c['url']).read_bytes();c.update(sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw))
(DATA/'cities.json').write_text(json.dumps(manifest,indent=2));print(json.dumps({'tiles':len(receipts),'image_bytes':(OUT/'boston.jpg').stat().st_size,'city_sha':hashlib.sha256((DATA/'boston.json').read_bytes()).hexdigest()}))
