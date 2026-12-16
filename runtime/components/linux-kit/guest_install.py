#!/usr/bin/env python3
"""Install a verified guest payload into a fresh Ubuntu home; leave Hermes paused."""
import configparser,hashlib,json,os,re,shutil,subprocess,sys,tarfile,tempfile
from pathlib import Path

def run(args,**kw):subprocess.run([str(x) for x in args],check=True,**kw)
def unpack(archive,target):
 with tarfile.open(archive) as tar:
  for m in tar:
   p=Path(m.name)
   if p.is_absolute() or '..' in p.parts or not (m.isfile() or m.islnk()):
    if m.isdir():continue
    raise RuntimeError('Unexpected guest payload entry')
   out=target/p;out.parent.mkdir(parents=True,exist_ok=True)
   if out.exists():raise RuntimeError('Guest payload would overwrite a file')
   if m.islnk():
    rel=Path(m.linkname);source=target/rel
    if rel.is_absolute() or '..' in rel.parts or not source.is_file() or source.is_symlink():raise RuntimeError('Unsafe/forward guest hard link')
    os.link(source,out,follow_symlinks=False)
   else:
    with tar.extractfile(m) as src,out.open('xb') as dest:shutil.copyfileobj(src,dest)
   out.chmod(m.mode&0o755)

def main():
 c=json.load(sys.stdin);home=Path.home()
 if str(home)!=c['guest_home'] or home.name!=c['guest_user']:raise RuntimeError('Guest identity differs from site configuration')
 if (home/'workloads').exists() or (home/'workload-env').exists():raise RuntimeError('Existing guest work; refusing overwrite')
 archive=Path(c['payload']);expected=c['sha256']
 with archive.open('rb') as f:
  if hashlib.file_digest(f,'sha256').hexdigest()!=expected:raise RuntimeError('Guest archive hash mismatch')
 stage=home/'.demo-package-stage';stage.mkdir(mode=0o700)
 unpack(archive,stage)
 manifest=json.loads((stage/'guest-manifest.json').read_text())
 for name,record in manifest['files'].items():
  p=stage/name
  if not p.is_file():raise RuntimeError('Missing declared guest source')
  with p.open('rb') as f:
   if hashlib.file_digest(f,'sha256').hexdigest()!=record['sha256']:raise RuntimeError('Guest source hash mismatch')
 shutil.move(stage/'hermes-agent',home/'hermes-agent');run([sys.executable,'-m','venv','--without-pip',home/'workload-env'])
 packages=home/'workload-env/lib/python3.12/site-packages'
 for p in (stage/'site-packages').iterdir():
  target=packages/p.name
  if target.exists():raise RuntimeError('Unexpected preexisting Python dependency')
  shutil.move(p,target)
 shutil.move(stage/'workloads',home/'workloads');work=home/'workloads'
 for folder in ['data','src','evidence','turns']:(work/folder).mkdir(exist_ok=True)
 for p in [*packages.rglob('*.pth'),*packages.rglob('*.py'),*packages.rglob('direct_url.json'),*work.glob('*.py'),*(home/'hermes-agent/tools').rglob('*.py')]:
  if p.is_file():
   try:text=p.read_text()
   except UnicodeError:continue
   text=re.sub(r'/home/[^/\s\x27\x22]+/(?=(?:hermes-agent|workload-env|workloads|\.hermes-vm))',str(home)+'/',text);p.write_text(text)
 assets=Path(c['assets'])
 if (assets/'workstation_view.html').is_file():shutil.copyfile(assets/'workstation_view.html',work/'workstation_view.html')
 for filename in ['esol.csv','N37W123.hgt.gz','provenance.json']:
  if (assets/filename).is_file():shutil.copyfile(assets/filename,work/'data'/filename)
 (home/'.local/bin').mkdir(parents=True,exist_ok=True)
 with tarfile.open(assets/'cua-driver-20261029.tar.gz') as archive:
  candidates=[m for m in archive if m.isfile() and Path(m.name).name=='cua-driver']
  if len(candidates)!=1:raise RuntimeError('Missing/ambiguous computer-use driver')
  with archive.extractfile(candidates[0]) as src,(home/'.local/bin/cua-driver').open('wb') as dst:shutil.copyfileobj(src,dst)
 (home/'.local/bin/cua-driver').chmod(0o755)
 if c['id']=='01':
  shutil.copyfile(assets/'FreeCAD.AppImage',home/'FreeCAD.AppImage');(home/'FreeCAD.AppImage').chmod(0o755)
  aec=home/'aec-source';aec.mkdir()
  with tarfile.open(assets/'aec-source.tar.gz') as archive:
   members=[m for m in archive if m.isfile()]
   for m in members:
    rel=Path(m.name)
    if rel.is_absolute() or '..' in rel.parts:raise RuntimeError('Unsafe AEC source archive')
    parts=rel.parts[1:] if len(rel.parts)>1 else rel.parts
    dest=aec.joinpath(*parts);dest.parent.mkdir(parents=True,exist_ok=True)
    with archive.extractfile(m) as src,dest.open('xb') as dst:shutil.copyfileobj(src,dst)
    dest.chmod(m.mode&0o755)
 # Rebuild entry-point scripts, never copy a venv's old absolute shebangs.
 for metadata in packages.glob('*.dist-info/entry_points.txt'):
  parser=configparser.ConfigParser(interpolation=None);parser.optionxform=str;parser.read(metadata)
  if not parser.has_section('console_scripts'):continue
  for name,value in parser.items('console_scripts'):
   if not re.fullmatch(r'[A-Za-z0-9_.-]+',name):raise RuntimeError('Unsafe console entry point')
   value=value.split('[',1)[0].strip()
   if ':' not in value:continue
   module,attribute=value.split(':',1)
   if not re.fullmatch(r'[A-Za-z0-9_.]+',module+attribute):raise RuntimeError('Unsafe console entry-point target')
   script=home/'workload-env/bin'/name
   script.write_text('#!'+str(home/'workload-env/bin/python')+'\nimport importlib,sys\nf=importlib.import_module('+repr(module)+')\nfor part in '+repr(attribute)+'.split("."): f=getattr(f,part)\nsys.exit(f())\n');script.chmod(0o755)
 role=c['role'];(work/'role.json').write_text(json.dumps(role,indent=2));(work/'TASK.md').write_text('# '+role['name']+'\n\n'+role['task']+'\n');(work/'STOP').write_text('Installation awaiting inference qualification.\n')
 state=home/'.hermes-vm';state.mkdir(mode=0o700)
 cfg={'model':{'default':'reflection/Beam-1.0-501B-A23B-NVFP4','provider':'custom','base_url':'http://__DGX_LOOPBACK__:'+('19006' if c['id']=='04' else '19002')+'/v1','api_key':c['token'],'context_length':524288,'max_tokens':32768},'terminal':{'backend':'local','cwd':str(work),'timeout':180},'agent':{'max_turns':2**63-1,'reasoning_effort':'low','api_max_retries':1,'verify_on_stop':False},'compression':{'enabled':True},'toolsets':['terminal','file','computer_use']}
 config=state/'config.yaml';config.write_text(json.dumps(cfg,indent=2));config.chmod(0o600)
 (work/'status.json').write_text(json.dumps({'name':role['name'],'running':False,'turn':0,'status':'awaiting-qualification'}))
 # Fresh desktop authentication; values stay on stdin/in private files, never argv.
 result=subprocess.run(['/usr/bin/tigervncpasswd','-f'],input=(c['vnc_password']+'\n').encode(),capture_output=True,check=True)
 vnc=home/'.vnc';vnc.mkdir(exist_ok=True);(vnc/'passwd').write_bytes(result.stdout);(vnc/'passwd').chmod(0o600)
 desktop=Path('/etc/systemd/system/swarm-desktop.service').read_text();desktop=re.sub(r'-geometry \d+x\d+','-geometry 1920x1080',desktop);desktop=desktop.replace('-SecurityTypes None','-SecurityTypes VncAuth -PasswordFile '+str(vnc/'passwd'))
 tmp=home/'.demo-desktop.service';tmp.write_text(desktop);run(['sudo','-n','install','-m','644',tmp,'/etc/systemd/system/swarm-desktop.service'])
 services=[('hermes-workload','run_agent.py'),('hermes-heartbeat','heartbeat.py'),('hermes-evidence','isaac_browser.py' if c['id']=='04' else 'workstation_view.py'),('hermes-desktop','hermes_desktop.py')]
 if c['id']=='04':services.append(('isaac-training-status','training_status.py'))
 for service,script in services:
  if not (work/script).exists():raise RuntimeError('Missing guest runtime: '+script)
  text='[Unit]\nDescription=Demo '+service+'\nAfter=swarm-desktop.service\n[Service]\nUser='+c['guest_user']+'\nWorkingDirectory='+str(work)+'\nEnvironment=HOME='+str(home)+'\nEnvironment=DISPLAY=:1\nEnvironment=XAUTHORITY='+str(home/'.Xauthority')+'\nEnvironment=HERMES_HOME='+str(state)+'\nEnvironment=PATH='+str(home/'workload-env/bin')+':'+str(home/'.local/bin')+':/usr/bin:/bin\nEnvironment=OMP_NUM_THREADS=2\nExecStart='+str(home/'workload-env/bin/python')+' '+str(work/script)+'\nRestart=on-failure\nRestartSec=15\nMemoryMax=12G\n[Install]\nWantedBy=multi-user.target\n'
  text=text.replace('Environment=OMP_NUM_THREADS=2','Environment=APPIMAGE_EXTRACT_AND_RUN=1\nEnvironment=OMP_NUM_THREADS=2')
  if script=='isaac_browser.py':text=text.replace('ExecStart='+str(home/'workload-env/bin/python'),'ExecStart=/usr/bin/python3')
  unit=home/('.demo-'+service+'.service');unit.write_text(text);run(['sudo','-n','install','-m','644',unit,'/etc/systemd/system/'+service+'.service'])
 run(['sudo','-n','systemctl','daemon-reload']);run(['sudo','-n','systemctl','restart','swarm-desktop.service'])
 run(['sudo','-n','systemctl','enable','hermes-workload.service'])
 run(['sudo','-n','systemctl','enable','--now','hermes-evidence.service','hermes-desktop.service','hermes-heartbeat.service'])
 if c['id']=='04':run(['sudo','-n','systemctl','enable','--now','isaac-training-status.service'])
 (home/'.demo-guest-receipt.json').write_text(json.dumps({'id':c['id'],'status':'INSTALLED_PAUSED','source_sha256':expected,'model_weights_included':False},indent=2))
 print('Guest installed; autonomous workload remains paused.')
if __name__=='__main__':main()
