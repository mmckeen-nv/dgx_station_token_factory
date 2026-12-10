from pathlib import Path
import urllib.request,json,hashlib,io
from PIL import Image
R=Path(__file__).resolve().parent.parent;A=R/'assets';records=json.loads((A/'ASSETS.json').read_text())
# Original NASA product and Celestia's credited spacecraft-image maps, retained with source notices.
for n,url,credit,note in [('enceladus','https://raw.githubusercontent.com/CelestiaProject/CelestiaContent/master/textures/hires/enceladus.jpg','FarGetaNik / NASA/JPL-Caltech/Space Science Institute/Lunar and Planetary Institute, via Celestia','Cassini global enhanced-color mosaic; not literal human-eye color.'),('europa','https://raw.githubusercontent.com/CelestiaProject/CelestiaContent/master/textures/hires/europa.jpg','John van Vliet / NASA / JPL / USGS, via Celestia','Composite spacecraft map; missing coverage may be reconstructed.'),('callisto','https://raw.githubusercontent.com/CelestiaProject/CelestiaContent/master/textures/hires/callisto.jpg','Askaniy Anpilogov / John van Vliet / NASA / JPL / USGS, via Celestia','Composite spacecraft map; missing coverage may be reconstructed.')]:
 p=A/(n+'.original')
 if not p.exists():p.write_bytes(urllib.request.urlopen(url,timeout=40).read())
 im=Image.open(io.BytesIO(p.read_bytes())).convert('RGB');print(n,im.size,flush=True);im.thumbnail((4096,2048));out=A/(n+'.jpg');im.save(out,quality=94)
 records=[r for r in records if r['id']!=n];records.append(dict(id=n,file=out.name,url=url,credit=credit,license='Upstream Celestia README attribution; retain celestia-README and celestia-LICENSE.md',notes=note,dimensions=im.size,sha256=hashlib.sha256(out.read_bytes()).hexdigest(),original_sha256=hashlib.sha256(p.read_bytes()).hexdigest(),processing='Resized and converted to JPEG'))
(A/'ASSETS.json').write_text(json.dumps(records,indent=2))
# Ring image retains its original alpha; map radial coordinate in the viewer.
url='https://play.solarsystemscope.com/textures/download/2k_saturn_ring_alpha.png';b=urllib.request.urlopen(url,timeout=30).read();(A/'saturn-ring.png').write_bytes(b)
