from pathlib import Path
import json,time,urllib.request,os
r=Path.home()/'workloads';s=Path.home()/'.hermes-vm'
while True:
 try:
  status=json.loads((r/'status.json').read_text());config=json.loads((s/'config.yaml').read_text());pid=status.get('pid');cmd=Path('/proc')/str(pid)/'cmdline';status['running']=bool(status.get('running') and cmd.exists() and b'hermes' in cmd.read_bytes())
  files=[f for f in (r/'evidence').rglob('*') if f.is_file()];status.update(evidence_files=len(files),last_artifact_at=max((f.stat().st_mtime for f in files),default=None));data={k:status.get(k) for k in ('name','running','turn','pid','evidence_files','last_artifact_at')}
  req=urllib.request.Request('http://__DGX_LOOPBACK__:19001/api/status',data=json.dumps(data).encode(),headers={'Content-Type':'application/json','Authorization':'Bearer '+config['model']['api_key']})
  with urllib.request.urlopen(req,timeout=8):pass
 except Exception:pass
 time.sleep(10)
