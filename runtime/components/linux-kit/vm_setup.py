#!/usr/bin/env python3
"""Fresh VM provisioning and guest installation using bundled ARM64 payloads."""
import argparse,hashlib,json,os,re,secrets,shlex,subprocess,sys
from pathlib import Path
from installer import config_read,atomic_json,digest,run

def provision_source(text,root,c):
 start=text.index("url='https://cloud-images.ubuntu.com/noble/current/'")
 end=text.index('own(base,0o444);',start)
 text=text[:start]+"provenance=json.loads((R/'image-provenance.json').read_text());expected=provenance['sha256'];url=provenance['url'].rsplit('/',1)[0]+'/'\n assert base.is_file(),'Bundled Ubuntu base image missing'\n assert hashlib.file_digest(base.open('rb'),'sha256').hexdigest()==expected,'Bundled Ubuntu image hash mismatch'\n "+text[end:]
 text=text.replace("'package_update':True","'package_update':False")
 text=re.sub(r"'packages':\[[^\]]+\]", "'packages':[]",text,count=1)
 prep="'runcmd':[['mkdir','-p','/mnt/demo-deps'],['mount','-t','9p','-o','trans=virtio,version=9p2000.L,ro','swarm-deps','/mnt/demo-deps'],['sh','-c','DEBIAN_FRONTEND=noninteractive dpkg -i /mnt/demo-deps/*.deb > /var/log/demo-dependencies.log 2>&1'],"
 if "'runcmd':[" not in text:raise RuntimeError('Unexpected provisioner schema')
 text=text.replace("'runcmd':[",prep,1)
 compile(text,'provision-release.py','exec');return text

def provision(root,c):
 if os.geteuid()!=0:raise RuntimeError('VM provisioning needs sudo; use sudo with this same config path')
 if c['guest_user']!='ubuntu' or c['guest_home']!='__DGX_GUEST_HOME__':raise RuntimeError('This cloud-image profile currently supports the Ubuntu default account only')
 apt=root/'offline-apt'
 if not (apt/'apt-lock.json').exists():raise RuntimeError('Offline Ubuntu package cache missing')
 for item in json.loads((apt/'apt-lock.json').read_text())['packages']:
  if digest(apt/item['file'])!=item['sha256']:raise RuntimeError('OS package hash mismatch')
 for executable in ['qemu-system-aarch64','qemu-img','cloud-localds']:
  import shutil
  if not shutil.which(executable):raise RuntimeError('Install bundled host OS prerequisites before provisioning VMs')
 host=root/'work/ubuntu-vms-20261028';launch=host/'launch.py';text=launch.read_text()
 if 'swarm-deps' not in text:
  text=text.replace('os.execv(args[0],args)',"args+=['-virtfs','local,path='+str(ROOT.parents[1]/'offline-apt')+',mount_tag=swarm-deps,security_model=none,readonly=on']\nos.execv(args[0],args)")
  compile(text,str(launch),'exec');launch.write_text(text)
 script=host/'provision-release.py';script.write_text(provision_source((host/'provision.py').read_text(),root,c))
 ids=['01','02','03'] if c['role']=='core' else ['04','05','06']
 run([sys.executable,script,'--ids',*ids],env={**os.environ,'HOME':str(root)})

def guest_install(root,c):
 if os.geteuid()==0:raise RuntimeError('Install guest software as the configured deployment user, not root')
 host=root/'work/ubuntu-vms-20261028';vms=root/'work/vm-workloads-20261028';manifest=json.loads((root/'release-manifest.json').read_text())
 if not (vms/'model-tokens.json').exists():raise RuntimeError('Pair the peer with the core canonical VM token store first')
 tokens=json.loads((vms/'model-tokens.json').read_text());roles=json.loads((vms/'source/roles.json').read_text())
 ids=['01','02','03'] if c['role']=='core' else ['04','05','06'];broker=root/'work/vm-desktop-broker-20261028';registry_path=broker/'registry.json';registry=json.loads(registry_path.read_text()) if registry_path.exists() else []
 for ident in ids:
  config=json.loads((host/('vm-'+ident)/'config.json').read_text());port=str(config['ssh_port']);dest=c['guest_user']+'@__DGX_LOOPBACK__'
  options=['-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','UserKnownHostsFile='+str(host/'known_hosts'),'-i',str(host/'vm_ed25519')]
  ssh=['ssh',*options,'-p',port,dest]
  target=c['guest_home']+'/.demo-install'
  payload=root/'guest-payloads'/('guest-'+ident+'.tar.gz');dep=manifest['dependencies']['guest-'+ident]
  expected=manifest['files'][dep['file']]['sha256']
  check=subprocess.run([*ssh,'cat '+shlex.quote(c['guest_home']+'/.demo-guest-receipt.json')],capture_output=True,text=True)
  installed=check.returncode==0
  if installed and json.loads(check.stdout).get('source_sha256')!=expected:raise RuntimeError('Existing guest belongs to another release')
  if not installed:
   run([*ssh,'mkdir -p -m 700 '+shlex.quote(target)])
   if digest(payload)!=expected:raise RuntimeError('Guest payload differs from release')
   assets=['cua-driver-20261029.tar.gz','esol.csv','N37W123.hgt.gz','provenance.json']
   if ident=='01':assets+=['aec-source.tar.gz','FreeCAD.AppImage']
   files=[payload,Path(__file__).with_name('guest_install.py'),Path(__file__).with_name('workstation_view.html'),*[vms/f for f in assets]]
   for source in files:
    if not source.is_file():raise RuntimeError('Missing guest asset '+source.name)
    run(['scp',*options,'-P',port,source,dest+':'+target+'/'])
  password_file=host/('vm-'+ident)/'vnc-secret'
  if installed and not password_file.exists():raise RuntimeError('Installed guest has lost its host-side VNC identity; inspect rather than rotate it')
  if not password_file.exists():password_file.write_text(secrets.token_urlsafe(12)[:8]+'\n');password_file.chmod(0o600)
  password=password_file.read_text().strip()
  request={'id':ident,'guest_home':c['guest_home'],'guest_user':c['guest_user'],'role':roles[ident],'token':tokens[ident],'vnc_password':password,'payload':target+'/'+payload.name,'sha256':expected,'assets':target}
  if not installed:run([*ssh,'python3 '+shlex.quote(target+'/guest_install.py')],input=json.dumps(request).encode())
  registry=[r for r in registry if r['id']!=ident];registry.append({'id':ident,'port':config['desktop_port'],'password':password})
  atomic_json(registry_path,registry)
  # Persistent inference/status tunnels; desktop forwarding is owned by VM provisioner.
  args=['/usr/bin/ssh','-N',*options,'-o','ExitOnForwardFailure=yes','-o','ServerAliveInterval=15','-o','ServerAliveCountMax=3','-R','__DGX_LOOPBACK__:19002:__DGX_LOOPBACK__:41082','-R','__DGX_LOOPBACK__:19001:__DGX_LOOPBACK__:41082','-R','__DGX_LOOPBACK__:19080:__DGX_LOOPBACK__:19080']
  if ident=='04':args+=['-R','__DGX_LOOPBACK__:19006:__DGX_LOOPBACK__:41086','-R','__DGX_LOOPBACK__:19004:__DGX_LOOPBACK__:41084','-R','__DGX_LOOPBACK__:19008:__DGX_LOOPBACK__:41088']
  args+=['-p',port,dest]
  unit=Path.home()/'.config/systemd/user'/('vm-workload-tunnel-'+ident+'.service');unit.parent.mkdir(parents=True,exist_ok=True)
  text='[Unit]\nDescription=Private guest inference tunnel '+ident+'\n[Service]\nExecStart='+' '.join(json.dumps(x) for x in args)+'\nRestart=always\nRestartSec=5\n[Install]\nWantedBy=default.target\n'
  if unit.exists() and unit.read_text()!=text:raise RuntimeError('Existing different guest tunnel unit')
  unit.write_text(text);run(['systemctl','--user','daemon-reload']);run(['systemctl','--user','enable','--now',unit.name])
 broker=root/'work/vm-desktop-broker-20261028';broker.mkdir(exist_ok=True)
 if registry:atomic_json(broker/'registry.json',registry)
 print('Local guests installed paused. Pair inter-station tunnels before enabling the fleet.')

def start_guests(root,c):
 from qualify import probe
 host=root/'work/ubuntu-vms-20261028';tokens=json.loads((root/'work/vm-workloads-20261028/model-tokens.json').read_text())
 ids=['01','02','03'] if c['role']=='core' else ['04','05','06'];commands=[]
 for ident in ids:
  config=json.loads((host/('vm-'+ident)/'config.json').read_text());ssh=['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','UserKnownHostsFile='+str(host/'known_hosts'),'-i',str(host/'vm_ed25519'),'-p',str(config['ssh_port']),c['guest_user']+'@__DGX_LOOPBACK__']
  run([*ssh,'test -f '+shlex.quote(c['guest_home']+'/.demo-guest-receipt.json')])
  probe('http://__DGX_LOOPBACK__:'+('41086' if ident=='04' else '41082')+'/v1','reflection/Beam-1.0-501B-A23B-NVFP4',tokens[ident])
  commands.append([*ssh,'rm -f '+shlex.quote(c['guest_home']+'/workloads/STOP')+' && sudo -n systemctl start hermes-workload.service'])
 for cmd in commands:run(cmd)
 print('Three local VM agents started after real text/tool gateway qualification.')

def main():
 p=argparse.ArgumentParser();p.add_argument('--config',type=Path,required=True);p.add_argument('action',choices=['provision','install-guests','start-guests']);a=p.parse_args();c=config_read(a.config);root=Path(c['root'])
 if not (root/'.installer-owner.json').exists():raise RuntimeError('Not an owned installation')
 if a.action=='provision':provision(root,c)
 elif a.action=='install-guests':guest_install(root,c)
 else:start_guests(root,c)
if __name__=='__main__':main()
