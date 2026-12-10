"""Operator-side intake only. Preview itself uses no internet."""
from pathlib import Path
import urllib.request,hashlib,json,io
from PIL import Image
R=Path(__file__).resolve().parent.parent
A=R/'assets'; records=[]
def fetch(name,url,credit,license,notes='',size=4096):
 out=A/(name+'.jpg')
 rawpath=A/(name+'.original')
 if not rawpath.exists(): rawpath.write_bytes(urllib.request.urlopen(url,timeout=60).read())
 raw=rawpath.read_bytes();im=Image.open(io.BytesIO(raw)).convert('RGB');im.thumbnail((size,size//2));im.save(out,quality=94)
 records.append(dict(id=name,file=out.name,url=url,credit=credit,license=license,notes=notes,dimensions=im.size,original_sha256=hashlib.sha256(raw).hexdigest(),sha256=hashlib.sha256(out.read_bytes()).hexdigest(),processing='Converted to JPEG; resized at most 4096x2048; no invented detail'))
 print(name,im.size,flush=True)
for name,remote in [('sun','2k_sun'),('mercury','2k_mercury'),('venus','2k_venus_atmosphere'),('earth','8k_earth_daymap'),('mars','8k_mars'),('jupiter','8k_jupiter'),('saturn','8k_saturn'),('uranus','2k_uranus'),('neptune','2k_neptune')]:
 fetch(name,'https://play.solarsystemscope.com/textures/download/'+remote+'.jpg','Solar System Scope / INOVE; based on NASA imagery','CC-BY-4.0','Presentation composite; enhanced color and some source-map gaps filled. Not a live image.')
fetch('moon','https://svs.gsfc.nasa.gov/vis/a000000/a004700/a004720/lroc_color_poles_4k.tif','NASA / Goddard / Scientific Visualization Studio; LRO','NASA media usage','CGI Moon Kit; color mosaic with polar albedo fill, aesthetically optimized.')
base='https://raw.githubusercontent.com/CelestiaProject/CelestiaContent/master/textures/hires/'
for name,filename,lic in [('io','io.png','CC-BY-4.0'),('ganymede','ganymede.jpg','CC-BY-3.0'),('phobos','phobos.jpg','CC-BY-3.0'),('deimos','deimos.jpg','CC0-1.0'),('titan','titan-clouds.jpg','CC-BY-4.0')]:
 license_text=urllib.request.urlopen(base+filename+'.license',timeout=30).read().decode()
 (A/(name+'.license')).write_text(license_text)
 fetch(name,base+filename,license_text,lic,'Spacecraft-image composite from Celestia contributors. Approximate visual orientation. Titan shown through opaque haze; not a visible-light surface map.')
# Remaining moon assets are added through their separately recorded official source pages.
(A/'ASSETS.json').write_text(json.dumps(records,indent=2))
V=R/'vendor'
for name,url in [('three.module.js','https://cdn.jsdelivr.net/npm/three@0.170.0/build/three.module.min.js'),('OrbitControls.js','https://cdn.jsdelivr.net/npm/three@0.170.0/examples/jsm/controls/OrbitControls.js'),('THREE-LICENSE.txt','https://cdn.jsdelivr.net/npm/three@0.170.0/LICENSE')]:
 b=urllib.request.urlopen(url,timeout=30).read()
 if name=='OrbitControls.js':b=b.replace(b"from 'three'",b"from './three.module.js'")
 (V/name).write_bytes(b)
