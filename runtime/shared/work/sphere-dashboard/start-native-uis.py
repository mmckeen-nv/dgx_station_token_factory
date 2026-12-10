"""Ensure native UIs exist beside the current workers, without restarting their jobs."""
import json,os,secrets,socket,subprocess,time
from pathlib import Path
ROOT=Path('__DGX_LINUX_HOME__/work/autonomous-fleet-20261027')
OUT=Path('__DGX_LINUX_HOME__/work/sphere-dashboard/native-ui-state');OUT.mkdir(mode=0o700,exist_ok=True)
NODE='/tools/node-v24.22.1-linux-arm64/bin'
def ready(port):
 try:
  with socket.create_connection(('__DGX_LOOPBACK__',port),timeout=.3):return True
 except OSError:return False
def start(runtime,i):
 id=f'{runtime}-{i:02d}';root=ROOT/'workers'/id;state=root/'state';container=f'swarm-autonomous-{id}-20261027'
 index=i if runtime=='hermes' else 20+i;port=43200+index;public=23100+index
 if ready(port):return
 base=['docker','exec','--workdir','/workspace',container,'env','PATH='+NODE+':/usr/local/bin:/usr/bin:/bin','HOME=/state/home','OMP_NUM_THREADS=1']
 if runtime=='hermes':cmd=base+['HERMES_HOME=/state/hermes','hermes','dashboard','--host','__DGX_LOOPBACK__','--port',str(port),'--skip-build','--no-open','--isolated']
 else:
  tokenfile=OUT/(id+'.token')
  if not tokenfile.exists():tokenfile.write_text(secrets.token_urlsafe(32));tokenfile.chmod(0o600)
  token=tokenfile.read_text().strip();cfg=json.loads((state/'openclaw.json').read_text())
  cfg['gateway']={'mode':'local','bind':'loopback','port':port,'auth':{'mode':'token','token':token},'controlUi':{'allowedOrigins':[f'http://__DGX_LOOPBACK__:{public}',f'http://localhost:{public}']}}
  target=state/'openclaw-ui.json';target.write_text(json.dumps(cfg));target.chmod(0o600)
  cmd=base+['OPENCLAW_STATE_DIR=/state/claw','OPENCLAW_CONFIG_PATH=/state/openclaw-ui.json','/tools/openclaw/node_modules/.bin/openclaw','gateway','run','--bind','loopback','--port',str(port)]
 with (OUT/(id+'.log')).open('a') as log:subprocess.Popen(cmd,stdout=log,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,start_new_session=True)
if __name__=='__main__':
 import sys
 while True:
  roster=json.loads((ROOT/'roster.json').read_text())['workers']
  retirement=ROOT/'retired-workers.json'
  retired=set(json.loads(retirement.read_text())['retired_ids']) if retirement.exists() else set()
  selected=[w for w in roster if w['runtime']=='hermes' and w['id'] not in retired]
  for w in selected if '--all' in sys.argv else selected[:1]:
   try:start(w['runtime'],int(w['id'].rsplit('-',1)[1]))
   except Exception as error:print(type(error).__name__,flush=True)
  if '--watch' not in sys.argv:break
  time.sleep(20)
