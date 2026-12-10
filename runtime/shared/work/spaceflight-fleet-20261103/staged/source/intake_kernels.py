"""Operator-only kernel intake. No agent network access; use ranged excerpts."""
from pathlib import Path
import subprocess,sys,urllib.request,hashlib,json,datetime
R=Path(__file__).resolve().parent.parent;K=R/'kernels';K.mkdir(exist_ok=True)
items=[('de440s-2026-2042.bsp','https://naif.jpl.nasa.gov/pub/naif/generic_kernels/spk/planets/de440s.bsp',None),('jup365-2026-2042.bsp','https://naif.jpl.nasa.gov/pub/naif/generic_kernels/spk/satellites/jup365.bsp','501,502,503,504,599')]
receipt=[]
for name,url,targets in items:
 p=K/name
 if not p.exists():
  cmd=[sys.executable,'-m','jplephem','excerpt']
  if targets:cmd+=['--targets',targets]
  subprocess.run(cmd+['2026/01/01','2042/01/01',url,str(p)],check=True)
 receipt.append(dict(file=name,url=url,sha256=hashlib.sha256(p.read_bytes()).hexdigest(),bytes=p.stat().st_size,coverage_requested=['2026-01-01','2042-01-01'],targets=targets))
for name,url in [('gm_de440.tpc','https://naif.jpl.nasa.gov/pub/naif/generic_kernels/pck/gm_de440.tpc'),('naif0012.tls','https://naif.jpl.nasa.gov/pub/naif/generic_kernels/lsk/naif0012.tls')]:
 p=K/name
 if not p.exists():p.write_bytes(urllib.request.urlopen(url,timeout=30).read())
 receipt.append(dict(file=name,url=url,sha256=hashlib.sha256(p.read_bytes()).hexdigest(),bytes=p.stat().st_size))
(K/'PROVENANCE.json').write_text(json.dumps({'retrieved_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'kernels':receipt},indent=2))
