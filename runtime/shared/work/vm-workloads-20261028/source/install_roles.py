from pathlib import Path
import json,subprocess,concurrent.futures,fcntl,time,hashlib
p=Path('__DGX_LINUX_HOME__/work/vm-workloads-20261028');r=Path('__DGX_LINUX_HOME__/work/ubuntu-vms-20261028');roles=json.loads((p/'source/roles.json').read_text());tokens=json.loads((p/'model-tokens.json').read_text());lock=(p/'roles.lock').open('w');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
def install(vm):
 c=json.loads((vm/'config.json').read_text());id=c['id'];role=roles[id];log=(p/('install-'+id+'.log')).open('a');done=p/('install-'+id+'.json')
 if done.exists() and json.loads(done.read_text()).get('complete'):return
 opts=['-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','UserKnownHostsFile='+str(r/'known_hosts'),'-i',str(r/'vm_ed25519')]
 def run(args,**kw):return subprocess.run(args,stdout=log,stderr=subprocess.STDOUT,check=True,**kw)
 def ssh(cmd,input=None):return run(['ssh',*opts,'-p',str(c['ssh_port']),'__DGX_GUEST_USER_AT____DGX_LOOPBACK__',cmd],input=input,text=True)
 def copy(src,dest):run(['scp',*opts,'-P',str(c['ssh_port']),str(src),'__DGX_GUEST_USER_AT____DGX_LOOPBACK__:'+dest])
 try:
  boot=p/('bootstrap-'+id+'.json');assert boot.exists() and json.loads(boot.read_text())['complete'],'Bootstrap not complete'
  # Persistent loopback-only guest forwards: no changes to VM or host network configuration.
  unit=Path.home()/'.config/systemd/user'/('vm-workload-tunnel-'+id+'.service');unit.parent.mkdir(parents=True,exist_ok=True)
  args=['/usr/bin/ssh','-N',*opts,'-o','ExitOnForwardFailure=yes','-o','ServerAliveInterval=15','-o','ServerAliveCountMax=3','-R','__DGX_LOOPBACK__:19080:__DGX_LOOPBACK__:19080','-R','__DGX_LOOPBACK__:19001:__DGX_LOOPBACK__:41080','-p',str(c['ssh_port']),'__DGX_GUEST_USER_AT____DGX_LOOPBACK__']
  unit.write_text('[Unit]\nDescription=Private guest workload package and inference tunnels '+id+'\n[Service]\nExecStart='+ ' '.join(args)+'\nRestart=always\nRestartSec=5\n[Install]\nWantedBy=default.target\n')
  run(['systemctl','--user','daemon-reload']);run(['systemctl','--user','enable','--now',unit.name])
  if role['apt']:ssh('sudo DEBIAN_FRONTEND=noninteractive apt-get -y -o Acquire::http::Proxy=http://__DGX_LOOPBACK__:19080 -o Acquire::https::Proxy=http://__DGX_LOOPBACK__:19080 install '+' '.join(role['apt']))
  if role['packages']:ssh('HTTP_PROXY=http://__DGX_LOOPBACK__:19080 HTTPS_PROXY=http://__DGX_LOOPBACK__:19080 ~/workload-env/bin/pip install --disable-pip-version-check '+' '.join(role['packages']))
  for f in ['run_agent.py','workstation_view.py']:copy(p/'source'/f,'__DGX_GUEST_HOME__/workloads/'+f)
  if id=='01':
   copy(p/'aec-source.tar.gz','__DGX_GUEST_HOME__/aec-source.tar.gz');ssh('mkdir -p ~/aec-source; tar -xzf ~/aec-source.tar.gz -C ~/aec-source --strip-components=1')
   copy(p/'FreeCAD.AppImage','__DGX_GUEST_HOME__/FreeCAD.AppImage')
   ssh('mkdir -p ~/Applications/FreeCAD ~/.local/bin; chmod +x ~/FreeCAD.AppImage; cd ~/Applications/FreeCAD; ~/FreeCAD.AppImage --appimage-extract > ~/workloads/freecad-extract.log; ln -sf __DGX_GUEST_HOME__/Applications/FreeCAD/squashfs-root/AppRun ~/.local/bin/freecad; DISPLAY=:1 XAUTHORITY=__DGX_GUEST_HOME__/.Xauthority timeout 30 ~/.local/bin/freecad freecadcmd --version')
  ssh('mkdir -p ~/workloads/data ~/workloads/evidence ~/.hermes-vm')
  if id=='02':copy(p/'N37W123.hgt.gz','__DGX_GUEST_HOME__/workloads/data/N37W123.hgt.gz')
  if id=='03':copy(p/'esol.csv','__DGX_GUEST_HOME__/workloads/data/esol.csv')
  provenance={'aec_commit':'ae75585dad7a3cfd2e5c8c36e395f93c775452f5','source':'https://registry.opendata.aws/terrain-tiles/' if id=='02' else 'https://deepchem.io/tutorials/an-introduction-to-moleculenet/','simulation':id in ['04','05']}
  if id in ('02','03'):provenance['sha256']=hashlib.sha256((p/('N37W123.hgt.gz' if id=='02' else 'esol.csv')).read_bytes()).hexdigest()
  config={'model':{'default':'reflection/Beam-1.0-501B-A23B-NVFP4','provider':'custom','base_url':'http://__DGX_LOOPBACK__:19001/v1','api_key':tokens[id],'context_length':131072,'max_tokens':32768},'terminal':{'backend':'local','cwd':'__DGX_GUEST_HOME__/workloads','timeout':180},'agent':{'max_turns':2**63-1,'reasoning_effort':'low','api_max_retries':1,'verify_on_stop':False},'compression':{'enabled':True}}
  # JSON is valid YAML; secrets are sent only over existing private SSH and remain mode0600.
  script="from pathlib import Path\nimport json,subprocess,os\nr=Path.home()/'workloads';s=Path.home()/'.hermes-vm'\n"
  for dest,data in [('role.json',role),('data/provenance.json',provenance)]:script+=f"(r/{dest!r}).write_text({json.dumps(data,indent=2)!r})\n"
  script+=f"(r/'TASK.md').write_text({('# '+role['name']+'\n\n'+role['task']+'\n')!r})\n"
  script+=f"f=s/'config.yaml';f.write_text({json.dumps(config)!r});f.chmod(0o600)\n"
  service='''[Unit]\nDescription=Autonomous Hermes workload\nAfter=swarm-desktop.service\n[Service]\nUser=ubuntu\nWorkingDirectory=__DGX_GUEST_HOME__/workloads\nEnvironment=HOME=__DGX_GUEST_HOME__\nEnvironment=DISPLAY=:1\nEnvironment=OMP_NUM_THREADS=4\nEnvironment=OPENBLAS_NUM_THREADS=4\nExecStart=/usr/bin/python3 -u __DGX_GUEST_HOME__/workloads/run_agent.py\nRestart=always\nRestartSec=20\nKillMode=control-group\nMemoryMax=12G\n[Install]\nWantedBy=multi-user.target\n'''
  viewer='''[Unit]\nDescription=Hermes real workload evidence desktop\nAfter=swarm-desktop.service\n[Service]\nUser=ubuntu\nEnvironment=HOME=__DGX_GUEST_HOME__\nEnvironment=DISPLAY=:1\nEnvironment=XAUTHORITY=__DGX_GUEST_HOME__/.Xauthority\nExecStart=__DGX_GUEST_HOME__/workload-env/bin/python __DGX_GUEST_HOME__/workloads/workstation_view.py\nRestart=always\nRestartSec=10\n[Install]\nWantedBy=multi-user.target\n'''
  script+="p=Path('/tmp/hermes-workload.service');p.write_text("+repr(service)+");q=Path('/tmp/hermes-evidence.service');q.write_text("+repr(viewer)+")\nsubprocess.run(['sudo','install','-m','644',str(p),'/etc/systemd/system/hermes-workload.service'],check=True)\nsubprocess.run(['sudo','install','-m','644',str(q),'/etc/systemd/system/hermes-evidence.service'],check=True)\nsubprocess.run(['sudo','systemctl','daemon-reload'],check=True)\nsubprocess.run(['sudo','systemctl','enable','--now','hermes-workload.service','hermes-evidence.service'],check=True)\n"
  ssh('python3 -',input=script)
  done.write_text(json.dumps({'id':id,'name':role['name'],'complete':True,'at':time.time()}))
 except Exception as e:done.write_text(json.dumps({'id':id,'complete':False,'error':str(e)[:250],'at':time.time()}))
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:list(pool.map(install,sorted(r.glob('vm-0[1-6]'))))
