"""Install the scoped agent egress boundary on a fresh host. Explicit privileged phase."""
import argparse,ipaddress,json,os,socket,subprocess
from pathlib import Path
from installer import config_read

def install(c):
 if os.geteuid()!=0:raise RuntimeError('This explicit host-policy phase requires sudo')
 root=Path(c['root']);src=root/'deployment/security';address=str(ipaddress.ip_address(socket.gethostbyname(c['core_host'])))
 if ':' in address:raise RuntimeError('The current controlled gateway profile needs a core IPv4 address')
 files={Path('/usr/local/lib/token-factory-agent-egress.py'):(src/'egress_policy.py').read_text().replace(c['core_host'],address),Path('/usr/local/lib/token-factory-egress-ready.py'):(src/'readiness.py').read_text()}
 unit='[Unit]\nDescription=Scoped Token Factory agent egress\nBefore=multi-user.target\n[Service]\nType=notify\nExecStart=/usr/bin/python3 /usr/local/lib/token-factory-agent-egress.py --watch\nRestart=on-failure\nRestartSec=2\n[Install]\nWantedBy=multi-user.target\n'
 files[Path('/etc/systemd/system/token-factory-agent-egress.service')]=unit
 ids=range(1,4) if c['role']=='core' else range(4,7)
 vm_units=[f'swarm-ubuntu-vm@{i:02d}.service' for i in ids]
 if c['role']=='peer':vm_units += [f'swarm-windows-arm-{i:02d}.service' for i in range(1,7)]
 policy={'vm_units':vm_units}
 files[Path('/etc/token-factory-agent-egress/config.json')]=json.dumps(policy,indent=2)+'\n'
 guard='[Unit]\nWants=token-factory-agent-egress.service\nAfter=token-factory-agent-egress.service\n[Service]\nSlice=swarmworkers.slice\nIPAddressAllow=\nIPAddressAllow=__DGX_LOOPBACK__/32\nIPAddressAllow=::1/128\nIPAddressAllow='+address+'/32\nIPAddressDeny=any\nExecStartPre=/usr/bin/python3 /usr/local/lib/token-factory-egress-ready.py\n'
 for name in ['swarm-ubuntu-vm@.service',*vm_units]:files[Path('/etc/systemd/system')/(name+'.d/80-token-factory-egress.conf')]=guard
 for p,text in files.items():
  if p.exists() and p.read_text()!=text:raise RuntimeError('Existing different policy file; inspect before replacing: '+str(p))
 for p,text in files.items():p.parent.mkdir(parents=True,exist_ok=True);p.write_text(text);p.chmod(0o644)
 subprocess.run(['systemctl','daemon-reload'],check=True);subprocess.run(['systemctl','enable','--now','token-factory-agent-egress.service'],check=True)
 subprocess.run(['/usr/bin/python3','/usr/local/lib/token-factory-egress-ready.py'],check=True)
 print('Scoped egress installed; direct agent internet denied, controlled inference retained.')
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--config',type=Path,required=True);a=p.parse_args();install(config_read(a.config))
