from pathlib import Path
import json,time,urllib.request
r=Path.home()/'workloads';p=Path.home()/'.hermes-vm/config.yaml'
while True:
 try:
  key=json.loads(p.read_text())['model']['api_key'];req=urllib.request.Request('http://__DGX_LOOPBACK__:19004/status',headers={'Authorization':'Bearer '+key})
  with urllib.request.urlopen(req,timeout=10) as h:d=json.load(h)
  (r/'isaac-live-status.json').write_text(json.dumps(d))
 except Exception:pass
 time.sleep(5)
