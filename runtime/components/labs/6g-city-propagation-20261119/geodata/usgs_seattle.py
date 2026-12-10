"""Replace corrupt Seattle terrain tiles with bounded official USGS3DEP data."""
import io,json,math,hashlib,urllib.request,urllib.parse
from pathlib import Path
import numpy as np
from PIL import Image
from pyproj import CRS,Transformer
from shapely.geometry import Polygon
ROOT=Path(__file__).resolve().parent;DATA=ROOT.parent/'data';RAW=ROOT/'raw'/'seattle-usgs';RAW.mkdir(exist_ok=True)
c=json.loads((DATA/'seattle.json').read_text());crs=CRS.from_proj4(c['proj']);back=Transformer.from_crs(crs,4326,always_xy=True);ox,oy=c['origin']['lon'],c['origin']['lat'];corners=[back.transform(x,y) for x in (-900,900) for y in (-900,900)];bbox=[min(p[0]for p in corners),min(p[1]for p in corners),max(p[0]for p in corners),max(p[1]for p in corners)]
params={'bbox':','.join(map(str,bbox)),'bboxSR':4326,'imageSR':4326,'size':'512,512','format':'tiff','pixelType':'F32','noData':'-9999','interpolation':'RSP_BilinearInterpolation','renderingRule':json.dumps({'rasterFunction':'None'}),'f':'json'}
url='https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/ImageServer/exportImage?'+urllib.parse.urlencode(params)
if not (RAW/'response.json').exists():
 with urllib.request.urlopen(url,timeout=90) as r:receipt=json.load(r)
 (RAW/'response.json').write_text(json.dumps(receipt,indent=2))
else:receipt=json.loads((RAW/'response.json').read_text())
if 'error'in receipt:raise ValueError(receipt)
if not (RAW/'terrain.tiff').exists():
 with urllib.request.urlopen(receipt['href'],timeout=90) as r:raw=r.read()
 (RAW/'terrain.tiff').write_bytes(raw)
a=np.array(Image.open(RAW/'terrain.tiff')).astype(float);ext=receipt['extent'];xmin,ymin,xmax,ymax=[ext[k]for k in ('xmin','ymin','xmax','ymax')]
print('source shape/range',a.shape,float(a.min()),float(a.max()),flush=True)
if a.ndim!=2 or not np.isfinite(a).all() or (a < -1000).any() or (a>10000).any():raise ValueError('USGS terrain contains invalid/nodata samples; no scene updated')
def elev(lo,la):
 x=(lo-xmin)/(xmax-xmin)*a.shape[1]-.5;y=(ymax-la)/(ymax-ymin)*a.shape[0]-.5;ix,iy=int(math.floor(x)),int(math.floor(y));fx,fy=x-ix,y-iy
 if not(0<=ix<a.shape[1]-1 and 0<=iy<a.shape[0]-1):raise ValueError('Scene point exceeds downloaded USGS terrain')
 return (1-fy)*((1-fx)*a[iy,ix]+fx*a[iy,ix+1])+fy*((1-fx)*a[iy+1,ix]+fx*a[iy+1,ix+1])
base=elev(ox,oy)
def ground(x,y):return elev(*back.transform(x,y))-base
for b in c['buildings']:
 p=Polygon(b['footprint'],b['holes']).representative_point();new=ground(p.x,p.y);b['base_z_m']=round(b['base_z_m']-b['ground_z_m']+new,4);b['ground_z_m']=round(new,4)
for road in c['roads']:
 for p in road['points_m']:p[2]=round(ground(*p[:2])+.15,4)
t=c['terrain'];x0,y0,x1,y1=t['bounds'];t['heights_m']=[[round(ground(x0+(x1-x0)*ix/(t['nx']-1),y0+(y1-y0)*iy/(t['ny']-1)),4)for ix in range(t['nx'])]for iy in range(t['ny'])];t['source']='USGS National Map3D Elevation Program (3DEP)';t['source_url']='https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/ImageServer';t['resolution_note']='Official3DEP raw floating-point DEM exported to512x512 then sampled49x49; source resolution/age vary';t['replacement_reason']='Mapzen Seattle tiles rejected because of invalid -22km elevation spikes; replaced entire Seattle DEM with official3DEP, no invented smoothing';c['origin']['elevation_reference_m']=round(base,4);c['attribution'].append('Seattle terrain: USGS National Map3D Elevation Program (3DEP), public domain')
(DATA/'seattle.json').write_text(json.dumps(c,separators=(',',':'),ensure_ascii=False));(RAW/'receipt.json').write_text(json.dumps({'request_url':url,'raster_sha256':hashlib.sha256((RAW/'terrain.tiff').read_bytes()).hexdigest(),'source_range_m':[float(a.min()),float(a.max())],'scene_sha256':hashlib.sha256((DATA/'seattle.json').read_bytes()).hexdigest()},indent=2))
m=json.loads((DATA/'cities.json').read_text())
for item in m['cities']:
 raw=(DATA/item['url']).read_bytes();item.update(sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw))
(DATA/'cities.json').write_text(json.dumps(m,indent=2));print('Seattle source replaced and geometry re-anchored',flush=True)
