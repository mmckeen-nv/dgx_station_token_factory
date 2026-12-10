import base64
import concurrent.futures
import subprocess
from pathlib import Path

src=Path(__file__).resolve().parent
def dispatch(site,code):
    args=['ssh','-S','__DGX_CORE_CONTROL_SOCKET__','__DGX_CORE_USER_AT____DGX_CORE_HOST__','python3 -'] if site=='linux' else ['ssh','-S','__DGX_WINDOWS_CONTROL_SOCKET__','lab@__DGX_WINDOWS_HOST__','wsl -d Ubuntu-24.04 -u root -- python3 -']
    return subprocess.run(args,input=code,text=True,check=True,capture_output=True).stdout

def install(site):
    station=site=='station'
    tool='__DGX_OPT_ROOT__/quantum-review' if station else '__DGX_LINUX_HOME__/work/quantum-review-20261208'
    job='__DGX_STATE_ROOT__/workers/windows-02/workspace/deliverables/job-900001' if station else '__DGX_LINUX_HOME__/work/windows-fleet-20261030/workers/windows-02/workspace/deliverables/job-000000'
    units='/etc/systemd/system' if station else '__DGX_LINUX_HOME__/.config/systemd/user'
    py='__DGX_OPT_ROOT__/cpu-venv/bin/python' if station else '/usr/bin/python3'
    mode='structure' if station else 'topology'
    command=f'{py} {tool}/build_review.py {job} {mode}'
    user=''
    if station: command='/usr/bin/setpriv --reuid 1000 --regid 1000 --clear-groups '+command
    svc='[Unit]\nDescription=Publish Quantum Lab review from saved evidence\n[Service]\nType=oneshot\n'+user+'NoNewPrivileges=yes\nExecStart='+command+'\nExecStartPost='+py+' -I '+tool+'/catalog_review.py '+site+'\n'
    ptr='[Unit]\nDescription=Refresh the Quantum Lab review after publication\n[Path]\nPathChanged='+job+'/artifact-manifest.json\nPathChanged='+job+('/quantum_simulator_lab.html' if station else '/index.html')+'\n[Install]\nWantedBy='+('multi-user.target' if station else 'default.target')+'\n'
    files={f'{tool}/{name}':(src/name).read_bytes() for name in ('build_review.py','review.html','catalog_review.py')}
    for name,body in [('swarm-quantum-review.service',svc),('swarm-quantum-review.path',ptr)]: files[units+'/'+name]=body.encode()
    sc=f"""import os,subprocess,base64,tempfile
from pathlib import Path
for n,s in { {k:base64.b64encode(v).decode() for k,v in files.items()}!r}.items():
 p=Path(n);p.parent.mkdir(parents=True,exist_ok=True);data=base64.b64decode(s)
 if p.exists() and data==p.read_bytes():continue
 with tempfile.NamedTemporaryFile(dir=p.parent,delete=False) as f:
  f.write(data);os.fchmod(f.fileno(),0o644)
 os.replace(f.name,p)
systemctl={['systemctl'] if station else ['systemctl','--user']}
for args in [['daemon-reload'],['enable','--now','swarm-quantum-review.path'],['start','swarm-quantum-review.service']]:
 subprocess.run(systemctl+args,check=True)
print(Path({job!r},'quantum-review/index.html').stat().st_size)
"""
    try:print(site,dispatch(site,sc),flush=True)
    except subprocess.CalledProcessError as e:print(site,e.stdout,e.stderr,flush=True);raise
with concurrent.futures.ThreadPoolExecutor() as ex:list(ex.map(install,['linux','station']))
