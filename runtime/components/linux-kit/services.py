#!/usr/bin/env python3
"""Render and explicitly activate owned demo services. No implicit fleet startup."""
import argparse,fcntl,json,os,shutil,subprocess,secrets,sys,time
from pathlib import Path
from installer import atomic_json,config_read,digest,run

def render_services(root,c):
 root=Path(root);out=root/'services';out.mkdir(exist_ok=True);work=root/'work'
 node=root/'runtime/node-web/bin/node';python=Path('/usr/bin/python3');fleet=work/'autonomous-fleet-20261027';routing=work/'flint-beam-routing-20261027';vms=work/'vm-workloads-20261028'
 py_path=':'.join(str(x) for x in [fleet,routing,routing/'switchyard-venv/lib/python3.12/site-packages',work/'cloud-upgrade-20261028/tokenizer-venv/lib/python3.12/site-packages'])
 common={'HOME':str(root),'PATH':str(node.parent)+':'+str(root/'.local/bin')+':/usr/local/bin:/usr/bin:/bin','PYTHONPATH':py_path,'PYTHONUNBUFFERED':'1','OMP_NUM_THREADS':'2','OPENBLAS_NUM_THREADS':'2','NEXT_TELEMETRY_DISABLED':'1','NODE_ENV':'production','SWARM_HOME':str(root)}
 services={};groups={'control':[],'fleet':[],'robotics':[]}
 def unit(name,args,cwd=root,group='control',env=None):
  text='[Unit]\nDescription=Packaged DGX demo '+name+'\nAfter=network-online.target\n[Service]\n'
  text+='WorkingDirectory='+str(cwd)+'\n'
  for key,value in {**common,**(env or {})}.items():text+='Environment='+json.dumps(key+'='+str(value))+'\n'
  text+='ExecStart='+' '.join(json.dumps(str(v)) for v in args)+'\nRestart=on-failure\nRestartSec=5\nUMask=0077\n[Install]\nWantedBy=default.target\n'
  filename=name+'.service';(out/filename).write_text(text);groups[group].append(filename);services[filename]={'cwd':str(cwd),'command':[str(x) for x in args]}
 if c['role']=='core':
  state=root/'.local/state/nemoclaw/openshell-docker-gateway'
  unit('openshell-gateway',[root/'.local/bin/openshell-gateway','--config',state/'openshell-gateway.toml','--bind-address','__DGX_LOOPBACK__','--port','8080'],env={'OPENSHELL_DB_URL':'sqlite:'+str(state/'openshell.db')})
  unit('nemoclaw-openshell-control',[node,root/'openshell_controller/server.mjs'],root/'openshell_controller',env={'HOSTNAME':'__DGX_LOOPBACK__','PORT':'3000'})
  unit('openshell-ui',[node,'node_modules/next/dist/bin/next','start','--hostname','__DGX_LOOPBACK__','--port','3002'],root/'openshell-ui-build-20261007')
  unit('openshell-controller-lan',[node,root/'.local/share/openshell-lan/proxy.cjs'])
  unit('swarm-agent-dashboard',[node,work/'code-agent-swarm/ide/extension/dashboard-server.cjs'],env={'SWARM_DASHBOARD_HOST':'__DGX_LOOPBACK__','SWARM_SIZE':'30','SWARM_LOCAL_METRICS_URL':'http://__DGX_LOOPBACK__:18002/metrics'})
  unit('swarm-inference-metrics',[node,root/'.config/swarm-inference/metrics.mjs'])
  unit('swarm-gpu-load',[python,root/'.config/swarm-inference/gpu-load.py'])
  unit('swarm-artifact-catalog',[python,work/'fleet-project-work-20261027/artifact_service.py','--fleet-root',fleet,'--store',work/'fleet-project-work-20261027/published','--port','3107'])
  unit('swarm-fleet-metrics',[python,work/'fleet-metrics-20261027/fleet_metrics.py','--fleet-root',fleet,'--routing-root',routing,'--state-dir',work/'fleet-metrics-20261027','--port','3106'])
  unit('swarm-sphere-dashboard',[node,work/'sphere-dashboard/server.cjs'],work/'sphere-dashboard',env={'SWARM_SOURCE':'http://__DGX_LOOPBACK__:3101'})
  unit('vm-workload-model-gateway-v2',[python,vms/'source/model_gateway_v2.py'])
  unit('vm-training-inference',[python,vms/'source/model_gateway_training.py'])
  unit('vm-package-proxy',[python,vms/'source/package_proxy.py'])
  unit('swarm-autonomous-fleet',[python,fleet/'supervisor.py'],fleet,'fleet')
  if (root/'runtime-profile.json').exists():
   p=out/'swarm-autonomous-fleet.service';p.write_text(p.read_text().replace('[Service]','[Service]\nExecStartPre=/usr/bin/python3 /usr/local/lib/token-factory-egress-ready.py'))
  unit('swarm-native-hermes-uis',[python,work/'sphere-dashboard/start-native-uis.py','--all','--watch'],work/'sphere-dashboard','fleet')
  # A timer publishes VM artifacts; it does not send agents extra work or prompts.
  name='swarm-vm-artifacts.service';(out/name).write_text('[Unit]\nDescription=Publish current VM artifacts\n[Service]\nType=oneshot\nEnvironment=HOME='+str(root)+'\nExecStart=/usr/bin/python3 '+str(work/'gallery-refine-20261028/publish_vms.py')+'\n')
  (out/'swarm-vm-artifacts.timer').write_text('[Unit]\nDescription=Publish current VM artifact snapshots\n[Timer]\nOnBootSec=20\nOnUnitActiveSec=20\nUnit=swarm-vm-artifacts.service\n[Install]\nWantedBy=timers.target\n')
  groups['control'].append('swarm-vm-artifacts.timer')
 else:
  isaac=work/'isaac-microduck-20261028'
  unit('isaac-microduck-training-api',[python,isaac/'source/training_api.py'],isaac,'robotics')
  unit('isaac-microduck-visualizer',[isaac/'IsaacLab/.venv/bin/python',isaac/'source/play_visualizer.py'],isaac/'IsaacLab','robotics')
 if c['role']=='core' and (work/'muse-watchdog-20261102/muse_watchdog.py').is_file():
  unit('swarm-muse-watchdog',[python,work/'muse-watchdog-20261102/muse_watchdog.py'],group='fleet')
 if c['role']=='core' and (work/'windows-fleet-20261030/gateway.py').is_file():
  unit('windows-fleet-gateway-20261030',[python,work/'windows-fleet-20261030/gateway.py'])
  unit('windows-fleet-tunnel-20261030',[python,work/'windows-fleet-20261030/tunnel.py'])
 limits={'swarm-fleet-metrics.service':('1G','2G'),'swarm-muse-watchdog.service':('96M','128M')}
 for filename,(high,maximum) in limits.items():
  p=out/filename
  if p.exists():p.write_text(p.read_text().replace('[Service]','[Service]\nMemoryHigh='+high+'\nMemoryMax='+maximum))
 atomic_json(out/'groups.json',groups,0o644);atomic_json(out/'commands.json',services,0o644)

def bootstrap(root,c):
 with (root/'bootstrap.lock').open('a+') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);_bootstrap(root,c)

def _bootstrap(root,c):
 env={**os.environ,'HOME':str(root),'PATH':str(root/'runtime/node-web/bin')+':'+str(root/'.local/bin')+':/usr/bin:/bin','NEXT_TELEMETRY_DISABLED':'1','NODE_ENV':'production','RAYON_NUM_THREADS':'2','UV_THREADPOOL_SIZE':'2'}
 if c['role']=='core':
  identity=root/'secrets/operator-login.json'
  if not identity.exists():atomic_json(identity,{'password':secrets.token_urlsafe(32),'auth_secret':secrets.token_urlsafe(48),'usage':'Private generated dashboard credentials; never distribute.'})
  credentials=json.loads(identity.read_text());password=credentials['password'];auth=credentials['auth_secret']
  for app in ['openshell_controller','openshell-ui-build-20261007']:
   dest=root/app/'.env.local'
   if app=='openshell_controller' and dest.is_file() and (dest.parent/'.fleet-auth-enrolled').exists():continue
   content='OPENSHELL_CONTROL_PASSWORD='+password+'\nOPENSHELL_CONTROL_AUTH_SECRET='+auth+'\nHOSTNAME=__DGX_LOOPBACK__\nPORT='+('3000' if app=='openshell_controller' else '3002')+'\n'
   if dest.exists() and dest.read_text()!=content:raise RuntimeError('Web identity differs from this installation; refusing rotation')
   dest.write_text(content);dest.chmod(0o600)
  gateway=root/'.local/state/nemoclaw/openshell-docker-gateway';gateway.mkdir(parents=True,exist_ok=True)
  if not (gateway/'tls').exists():run([root/'.local/bin/openshell-gateway','generate-certs','--output-dir',gateway/'tls'],env=env,stdout=subprocess.DEVNULL)
  if not all((gateway/'tls'/p).is_file() for p in ['ca.crt','client/tls.crt','client/tls.key','jwt/kid','jwt/public.pem','jwt/signing.pem']):raise RuntimeError('Partial gateway identity; inspect before retrying')
  (gateway/'jwt').mkdir(exist_ok=True)
  for f in ['kid','public.pem','signing.pem']:shutil.copyfile(gateway/'tls/jwt'/f,gateway/'jwt'/f);(gateway/'jwt'/f).chmod(0o600)
  config=(root/'templates/openshell-gateway.toml.in').read_text().replace('@GATEWAY_STATE@',str(gateway)).replace('@USER_BIN@',str(root/'.local/bin')).replace('@SUPERVISOR_IMAGE@','sha256:f4226253a3525c3832adac5b38b419a0f27d1e915effe565b5885e20f93cd5e9')
  (gateway/'openshell-gateway.toml').write_text(config);(gateway/'openshell-gateway.toml').chmod(0o600)
  for app in ['openshell_controller','openshell-ui-build-20261007']:
   log=root/'logs'/('build-'+app+'.log')
   with log.open('w') as stream:run([root/'runtime/node-web/bin/node',root/app/'node_modules/next/dist/bin/next','build'],cwd=root/app,env=env,stdout=stream,stderr=subprocess.STDOUT)
  token_file=root/'work/vm-workloads-20261028/model-tokens.json'
  if not token_file.exists():atomic_json(token_file,{f'{i:02d}':secrets.token_urlsafe(32) for i in range(1,7)})
  windows=root/'work/windows-fleet-20261030'
  if windows.is_dir():
   for directory in ['status','workers','control','control-polls','guest-receipts']:(windows/directory).mkdir(exist_ok=True)
   if not (windows/'worker-tokens.json').exists():atomic_json(windows/'worker-tokens.json',{f'windows-{i:02d}':secrets.token_urlsafe(32) for i in range(1,7)})
   if not (windows/'deployment-state.json').exists():atomic_json(windows/'deployment-state.json',{'start_workers':False,'status':'AWAITING_WINDOWS_PROVISIONING'})
  for name,entry in [('nemoclaw','nemoclaw.js'),('nemohermes','nemohermes.js')]:
   p=root/'.local/bin'/name;p.write_text('#!/bin/sh\nexec "'+str(root/'runtime/node-web/bin/node')+'" "'+str(root/'NemoClaw/bin'/entry)+'" "$@"\n');p.chmod(0o755)
 atomic_json(root/'bootstrap.json',{'status':'CONFIGURED_STOPPED','role':c['role'],'web_built':c['role']=='core','credentials_generated':c['role']=='core'})

def install_units(root):
 dest=Path.home()/'.config/systemd/user';dest.mkdir(parents=True,exist_ok=True)
 files=list((root/'services').glob('*.service'))+list((root/'services').glob('*.timer'))
 for p in files:
  if (dest/p.name).exists() and (dest/p.name).read_bytes()!=p.read_bytes():raise RuntimeError('Existing unowned/different unit: '+p.name)
 for p in files:shutil.copyfile(p,dest/p.name)
 run(['systemctl','--user','daemon-reload'])

def activate(root,c,group):
 if not (root/'bootstrap.json').exists():raise RuntimeError('Configure and build the installation first')
 if group=='fleet':
  proof=root/'qualification.json'
  if not proof.exists() or json.loads(proof.read_text()).get('local_text_and_tools') is not True:raise RuntimeError('Qualify local inference with actual text/tool round trips before starting workers')
  q=json.loads(proof.read_text());owner=json.loads((root/'.installer-owner.json').read_text())
  if q.get('site_sha256')!=digest(root/'site.json') or q.get('manifest_sha256')!=owner['manifest_sha256'] or time.time()-q.get('at',0)>86400:raise RuntimeError('Qualification is stale or belongs to another installation; rerun it')
  stop=root/'work/autonomous-fleet-20261027/STOP'
  if stop.exists():raise RuntimeError('Operator STOP is present; remove it only after reviewing qualification')
 if group=='robotics':
  if c['role']!='peer':raise RuntimeError('Robotics runs on the peer')
  isaac=root/'work/isaac-microduck-20261028'
  if (isaac/'STOP').exists():raise RuntimeError('Robotics STOP is present; remove it only when GPU headroom is available')
  free=int(subprocess.check_output(['nvidia-smi','--query-gpu=memory.free','--format=csv,noheader,nounits'],text=True).strip().splitlines()[0])
  if free<24576:raise RuntimeError('Robotics requires at least 24 GiB free GPU memory at admission')
  run([isaac/'IsaacLab/.venv/bin/python','-c','import torch,isaaclab,isaaclab_assets,isaaclab_tasks,newton,mujoco,viser; assert torch.cuda.is_available()'],cwd=isaac/'IsaacLab')
  atomic_json(isaac/'ready.json',{'source_commit':'210ee799cf32185fae48f3207a71310a2532bd2a','environment_imports':True,'cuda_available':True,'training_experiment_validated':False,'at':time.time()})
 groups=json.loads((root/'services/groups.json').read_text())
 for name in groups[group]:run(['systemctl','--user','enable','--now',name])
 if group=='control' and c['role']=='core':
  env={**os.environ,'HOME':str(root)};gateway=root/'.local/state/nemoclaw/openshell-docker-gateway';cli=root/'.config/openshell/gateways/nemoclaw/mtls';cli.mkdir(parents=True,exist_ok=True)
  for source,name in [('ca.crt','ca.crt'),('client/tls.crt','tls.crt'),('client/tls.key','tls.key')]:shutil.copyfile(gateway/'tls'/source,cli/name);(cli/name).chmod(0o600)
  marker=root/'gateway-registered.json'
  if not marker.exists():
   run([root/'.local/bin/openshell','gateway','add','https://__DGX_LOOPBACK__:8080','--local','--name','nemoclaw'],env=env);atomic_json(marker,{'name':'nemoclaw'})
  run([root/'.local/bin/openshell','gateway','select','nemoclaw'],env=env)
  run([root/'.local/bin/openshell','sandbox','list'],env=env)

def main():
 p=argparse.ArgumentParser();p.add_argument('--config',type=Path,required=True);p.add_argument('action',choices=['render','bootstrap','install-units','start-control','start-fleet','start-robotics']);a=p.parse_args();c=config_read(a.config);root=Path(c['root'])
 if not (root/'.installer-owner.json').exists():raise RuntimeError('Not an owned installer destination')
 if a.action=='render':render_services(root,c)
 elif a.action=='bootstrap':bootstrap(root,c)
 elif a.action=='install-units':install_units(root)
 else:activate(root,c,a.action.removeprefix('start-'))
if __name__=='__main__':main()
