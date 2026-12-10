from pathlib import Path
import os,json,hashlib,tarfile,subprocess
home=Path.home(); archive=Path('/tmp/cua-driver-20261029.tar.gz');root=home/'workloads'; state=home/'.hermes-vm'; dest=home/'.local/lib/cua-driver-20261029'
assert hashlib.sha256(archive.read_bytes()).hexdigest()=='2c49efc4fc9a44a9246c7ef84ef8f1fff53f065cf6217dfd5c2e69175dc594a4'
dest.mkdir(parents=True,exist_ok=True)
with tarfile.open(archive) as t:
 for member in t.getmembers():
  parts=Path(member.name).parts[1:]
  if not parts:continue
  member.name=str(Path(*parts));t.extract(member,dest,filter='data')
bin=home/'.local/bin';bin.mkdir(parents=True,exist_ok=True);link=bin/'cua-driver'
if link.is_symlink():link.unlink()
assert not link.exists();link.symlink_to('../lib/cua-driver-20261029/cua-driver')
env=dict(os.environ,HTTP_PROXY='http://__DGX_LOOPBACK__:19080',HTTPS_PROXY='http://__DGX_LOOPBACK__:19080',NO_PROXY='localhost,__DGX_LOOPBACK__')
subprocess.run([str(home/'workload-env/bin/python'),'-m','pip','install','mcp==1.26.0','starlette==1.0.1'],env=env,check=True,stdout=subprocess.DEVNULL)
# Tool's explicit human-controller hold supplements the existing approval checks.
tool=home/'hermes-agent/tools/computer_use/tool.py';s=tool.read_text();backup=tool.with_name('tool.before-vm-control-20261029.py')
if not backup.exists():backup.write_text(s)
needle='    # Safety: validate actions before approval prompt.\n'
guard='''    # The live desktop control lease belongs to the human operator.
    from pathlib import Path
    if action in _DESTRUCTIVE_ACTIONS and (Path.home() / "workloads/HUMAN_CONTROL").exists():
        return json.dumps({"error": "Human operator currently controls this desktop. Continue file/terminal work and retry after release.", "code": "human_control_active"})

'''
if 'human_control_active' not in s:
 assert needle in s;s=s.replace(needle,guard+needle,1);tool.write_text(s)
# The custom model ID points at a vision-capable Switchyard route, not directly at text-only Beam.
cfg=state/'config.yaml';data=json.loads(cfg.read_text());data['model']['supports_vision']=True;tmp=cfg.with_suffix('.tmp');tmp.write_text(json.dumps(data,indent=2));tmp.chmod(0o600);tmp.replace(cfg)
run=root/'run_agent.py';s=run.read_text();backup=root/'run_agent.before-computer-use-20261029.py'
if not backup.exists():backup.write_text(s)
s=s.replace("'--toolsets','terminal,file'","'--toolsets','terminal,file,computer_use'")
s=s.replace("XAUTHORITY=str(HOME/'.Xauthority'),", "XAUTHORITY=str(HOME/'.Xauthority'),DBUS_SESSION_BUS_ADDRESS='unix:path=/run/user/'+str(os.getuid())+'/bus',")
needle='Use ~/workloads/evidence/cycle-NNNNNN'
contract='''You have the real computer_use tool for this VM's desktop: list_windows, capture, click, type, key, scroll and drag. Use capture(mode='ax') first when the accessibility tree suffices; capture(mode='som' or 'vision') sends images through the vision-capable Switchyard route. Verify the current window and visible target before clicking; use the newest element/screenshot coordinates and verify the result afterward. Only operate this workload's apps; never change system/network settings or other agents. If HUMAN_CONTROL exists in ~/workloads, a user owns the keyboard/mouse: do file/terminal analysis without changing desktop windows until it is removed. Prefer background targeting by app/window. Do not dismiss permission prompts, bypass access controls, or invent a successful click. Keep a real workload view visible and publish accurate visual evidence. '''
if 'You have the real computer_use tool' not in s:
 assert needle in s;s=s.replace(needle,contract+needle,1)
compile(s,str(run),'exec');run.write_text(s)
receipt={'driver_version':'0.38.1-nightly.20261029.40817551945','upstream_checksum_verified':True,'toolset_in_runner':'terminal,file,computer_use','human_control_guard':True,'vision_via_switchyard':True,'runner_reload':'pending-safe-turn-boundary'}
(root/'computer-use-install.json').write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt))
