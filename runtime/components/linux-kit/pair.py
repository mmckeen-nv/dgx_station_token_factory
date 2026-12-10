#!/usr/bin/env python3
"""Pair fresh core/peer installations over already trusted operator SSH.

Creates only scoped demo keys/tunnels and canonical VM credentials. Never adjusts
host routes, interfaces, firewall rules, models, or workload state.
"""
import argparse,json,os,shlex,subprocess,sys
from pathlib import Path
from installer import atomic_json,checked_path,config_read,run

def key(path):
 path.parent.mkdir(parents=True,exist_ok=True)
 if not path.exists():run(['ssh-keygen','-q','-t','ed25519','-N','','-C','packaged-demo','-f',path],stdout=subprocess.DEVNULL)
 path.chmod(0o600);return path.with_suffix('.pub').read_text().strip()
def authorize(line):
 folder=Path.home()/'.ssh';folder.mkdir(mode=0o700,exist_ok=True);p=folder/'authorized_keys'
 lines=p.read_text().splitlines() if p.exists() else []
 if line not in lines:
  with p.open('a') as f:f.write(line+'\n')
 p.chmod(0o600)
def unit(path,description,args):
 text='[Unit]\nDescription='+description+'\nAfter=network-online.target\n[Service]\nExecStart='+' '.join(json.dumps(str(v)) for v in args)+'\nRestart=always\nRestartSec=5\n[Install]\nWantedBy=default.target\n'
 if path.exists() and path.read_text()!=text:raise RuntimeError('Different existing unit: '+path.name)
 path.parent.mkdir(parents=True,exist_ok=True);path.write_text(text)

def main():
 p=argparse.ArgumentParser();p.add_argument('--config',type=Path,required=True);p.add_argument('--peer-root',required=True);a=p.parse_args();c=config_read(a.config);root=Path(c['root']);peer_root=checked_path(a.peer_root,'peer-root')
 if c['role']!='core':raise RuntimeError('Run pairing on the core')
 ssh=['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes',c['user']+'@'+c['peer_host']]
 broker=root/'work/vm-desktop-broker-20261028';pub=key(broker/'peer_ed25519');evidence=root/'work/gallery-refine-20261028';evidence_pub=key(evidence/'vm-evidence-readonly');metrics_pub=key(root/'secrets/metrics-peer');control_pub=key(root/'work/pause-work-20261102/peer_ed25519')
 core_host_key=Path('/etc/ssh/ssh_host_ed25519_key.pub').read_text().strip().split()[:2]
 request={'root':str(peer_root),'core_root':str(root),'core_host':c['core_host'],'core_user':c['user'],'core_host_key':' '.join(core_host_key),'desktop_public_key':pub,'evidence_public_key':evidence_pub,'metrics_public_key':metrics_pub,'work_control_public_key':control_pub,'tokens':json.loads((root/'work/vm-workloads-20261028/model-tokens.json').read_text())}
 remote=r'''
import json,sys,subprocess,os
from pathlib import Path
c=json.load(sys.stdin);root=Path(c['root']);site=json.loads((root/'site.json').read_text())
if site['role']!='peer' or site['root']!=str(root) or not (root/'.installer-owner.json').exists():raise RuntimeError('Wrong peer installation')
keys=Path.home()/'.ssh/authorized_keys';keys.parent.mkdir(mode=0o700,exist_ok=True)
lines=keys.read_text().splitlines() if keys.exists() else []
entries=['restrict,port-forwarding,command="/bin/false",permitopen="__DGX_LOOPBACK__:15914",permitopen="__DGX_LOOPBACK__:15915",permitopen="__DGX_LOOPBACK__:15916",permitopen="__DGX_LOOPBACK__:41088" '+c['desktop_public_key'],'restrict,command="/usr/bin/python3 '+str(root/'work/gallery-refine-20261028/export_host.py')+'" '+c['evidence_public_key'],'restrict,command="nvidia-smi --query-gpu=utilization.gpu,memory.used,memory.total --format=csv,noheader,nounits" '+c['metrics_public_key']]
entries.append('restrict,command="/usr/bin/env HOME='+str(root)+' /usr/bin/python3 '+str(root/'work/pause-work-20261102/work-host.py')+' --peer" '+c['work_control_public_key'])
with keys.open('a') as out:
 for line in entries:
  if line not in lines:out.write(line+'\n')
keys.chmod(0o600)
p=root/'secrets/core-forward-ed25519'
if not p.exists():subprocess.run(['ssh-keygen','-q','-t','ed25519','-N','','-C','packaged-demo-forward','-f',str(p)],check=True,stdout=subprocess.DEVNULL)
p.chmod(0o600)
known=root/'secrets/core-known-hosts';known.write_text(c['core_host']+' '+c['core_host_key']+'\n');known.chmod(0o600)
tokens=root/'work/vm-workloads-20261028/model-tokens.json'
tokens.parent.mkdir(parents=True,exist_ok=True)
if tokens.exists() and json.loads(tokens.read_text())!=c['tokens']:raise RuntimeError('Peer has different VM credentials; refusing automatic rotation')
tokens.write_text(json.dumps(c['tokens']));tokens.chmod(0o600)
args=['/usr/bin/ssh','-N','-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','StrictHostKeyChecking=yes','-o','ExitOnForwardFailure=yes','-o','ServerAliveInterval=15','-o','UserKnownHostsFile='+str(known),'-i',str(p),'-L','__DGX_LOOPBACK__:41082:__DGX_LOOPBACK__:41082','-L','__DGX_LOOPBACK__:41086:__DGX_LOOPBACK__:41086','-L','__DGX_LOOPBACK__:19080:__DGX_LOOPBACK__:19080',c['core_user']+'@'+c['core_host']]
unit=Path.home()/'.config/systemd/user/vm-workload-core-forward-v2.service';unit.parent.mkdir(parents=True,exist_ok=True)
text='[Unit]\nDescription=Packaged private core inference forwards\nAfter=network-online.target\n[Service]\nExecStart='+' '.join(json.dumps(x) for x in args)+'\nRestart=always\nRestartSec=5\n[Install]\nWantedBy=default.target\n'
if unit.exists() and unit.read_text()!=text:raise RuntimeError('Different existing forward unit')
unit.write_text(text)
hostkey=Path('/etc/ssh/ssh_host_ed25519_key.pub').read_text().split()[:2]
registry=root/'work/vm-desktop-broker-20261028/registry.json'
print(json.dumps({'public_key':p.with_suffix('.pub').read_text().strip(),'host_key':' '.join(hostkey),'registry':json.loads(registry.read_text()) if registry.exists() else []}))
'''
 # The transfer can contain VM/VNC credentials. Keep stdout in memory and never print it.
 script='import io,sys\nsys.stdin=io.StringIO('+repr(json.dumps(request))+')\n'+remote
 r=subprocess.run([*ssh,'python3 -'],input=script,text=True,capture_output=True)
 if r.returncode:raise RuntimeError('Peer pairing failed; inspect its owned installation state (remote output withheld)')
 reply=json.loads(r.stdout)
 authorize('restrict,port-forwarding,command="/bin/false",permitopen="__DGX_LOOPBACK__:41082",permitopen="__DGX_LOOPBACK__:41086",permitopen="__DGX_LOOPBACK__:19080" '+reply['public_key'])
 for known in [broker/'known_hosts',evidence/'station2-known-hosts',root/'secrets/metrics-known-hosts',root/'work/pause-work-20261102/known_hosts']:
  known.parent.mkdir(parents=True,exist_ok=True);known.write_text(c['peer_host']+' '+reply['host_key']+'\n'+c['peer_fabric']+' '+reply['host_key']+'\n');known.chmod(0o600)
 args=['/usr/bin/ssh','-N','-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','StrictHostKeyChecking=yes','-o','ExitOnForwardFailure=yes','-o','ServerAliveInterval=15','-o','UserKnownHostsFile='+str(broker/'known_hosts'),'-i',str(broker/'peer_ed25519')]
 for local,remote in [(16014,15914),(16015,15915),(16016,15916),(41089,41088)]:args+=['-L',f'__DGX_LOOPBACK__:{local}:__DGX_LOOPBACK__:{remote}']
 args.append(c['user']+'@'+c['peer_host']);unitfile=Path.home()/'.config/systemd/user/swarm-vm-desktop-peer.service';unit(unitfile,'Packaged peer desktop and visualizer forwards',args)
 registry_path=broker/'registry.json';registry=json.loads(registry_path.read_text()) if registry_path.exists() else [];registry=[r for r in registry if r['id'] in ['01','02','03']]
 for r in reply['registry']:
  if r['id'] not in ['04','05','06']:raise RuntimeError('Unexpected peer desktop identity')
  registry.append({**r,'port':16010+int(r['id'])})
 atomic_json(registry_path,registry)
 run(['systemctl','--user','daemon-reload']);run(['systemctl','--user','enable','--now',unitfile.name])
 run([*ssh,'systemctl --user daemon-reload && systemctl --user enable --now vm-workload-core-forward-v2.service'],stdout=subprocess.DEVNULL)
 print('Stations paired. Run again after installing peer guests to register their desktops.')
if __name__=='__main__':main()
