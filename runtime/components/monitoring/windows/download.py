from pathlib import Path
import subprocess,shutil,hashlib,sys
r=Path('C:/tools/swarm-grafana')
def get(url,name,digest):
 p=r/name
 if not p.exists() or hashlib.file_digest(p.open('rb'),'sha256').hexdigest()!=digest:
  subprocess.run(['curl.exe','-fL','--retry','2','--connect-timeout','10','--max-time','180','-sS',url,'-o',str(p)],check=True)
 with p.open('rb') as f:assert hashlib.file_digest(f,'sha256').hexdigest()==digest
 subprocess.run(['tar.exe','-xf',str(p),'-C',str(r)],check=True)
 print(name,'OK',flush=True)
from concurrent.futures import ThreadPoolExecutor
with ThreadPoolExecutor(2) as ex:
 jobs=[ex.submit(get,*a) for a in [
 ('https://dl.grafana.com/grafana/release/13.3.2/grafana_13.3.2_44555861735_windows_arm64.tar.gz','grafana.tar.gz','096762db370869d0b76563d293c55dcbf0454c8241058001f190b145e14a9de6'),
 ('https://github.com/prometheus/prometheus/releases/download/v3.16.0/prometheus-3.16.0.windows-amd64.zip','prometheus.zip','89c03c2f24400fb58668440b6d7226f68564acda27d657e77acfbda42be32cb3')]]
 for j in jobs:j.result()
