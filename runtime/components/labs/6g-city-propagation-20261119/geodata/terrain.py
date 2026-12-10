import math,io,json,hashlib,urllib.request
from pathlib import Path
from PIL import Image
ZOOM=14
ROOT=Path(__file__).resolve().parent/'raw'/'terrain'
ROOT.mkdir(parents=True,exist_ok=True)
CACHE={}; RECEIPTS={}
def xy(lon,lat,z=ZOOM):return (lon+180)/360*2**z,(1-math.asinh(math.tan(math.radians(lat)))/math.pi)/2*2**z
def tile(x,y):
 key=(x,y)
 if key not in CACHE:
  p=ROOT/f'{ZOOM}-{x}-{y}.png';url=f'https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{ZOOM}/{x}/{y}.png'
  if not p.exists():
   req=urllib.request.Request(url,headers={'User-Agent':'TokenFactoryCityPropagationResearch/1.0'})
   with urllib.request.urlopen(req,timeout=45) as r:raw=r.read()
   p.write_bytes(raw)
  raw=p.read_bytes();CACHE[key]=Image.open(io.BytesIO(raw)).convert('RGB');RECEIPTS[str(p.name)]={'url':url,'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)}
 return CACHE[key]
def pixel(px,py):
 tx,ty=math.floor(px/256),math.floor(py/256);r,g,b=tile(tx,ty).getpixel((px%256,py%256));return r*256+g+b/256-32768

def elevation(lon,lat):
 x,y=xy(lon,lat);px,py=x*256-.5,y*256-.5;ix,iy=math.floor(px),math.floor(py);fx,fy=px-ix,py-iy
 return (1-fy)*((1-fx)*pixel(ix,iy)+fx*pixel(ix+1,iy))+fy*((1-fx)*pixel(ix,iy+1)+fx*pixel(ix+1,iy+1))

def receipt():
 (ROOT/'sources.json').write_text(json.dumps({'format':'Mapzen Terrarium','decode':'R*256+G+B/256-32768 metres','source':'https://registry.opendata.aws/terrain-tiles/','native_resolution':'Varies by underlying source. Tile resolution is not native accuracy.','interpolation':'Bilinear','tiles':RECEIPTS},indent=2))
