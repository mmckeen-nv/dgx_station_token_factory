#!/usr/bin/env python3
"""Relocatable, offline-capable staging installer for the two-station demo.

No service is started, no network is configured, and no model is downloaded by
installation. Activation is a separate operator action after model qualification.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import secrets
import shutil
import subprocess
import sys
import tarfile
import tempfile

SCHEMA = 1
TOKEN = re.compile(r'@@([A-Z_]+)@@')
SAFE_PATH = re.compile(r'^/[A-Za-z0-9_./-]+$')
CONFIG_KEYS = {'schema','root','role','user','core_host','peer_host','core_fabric','peer_fabric','fabric_interface','fabric_hca','fabric_gid','beam_weights','flint_weights','gpu_cdi','nvidia_key_file','guest_home','guest_user','muse_weights','peer_root','peer_ssh_identity','peer_known_hosts','windows_base_disk'}

def digest(path):
    with Path(path).open('rb') as stream: return hashlib.file_digest(stream, 'sha256').hexdigest()

def atomic_json(path, value, mode=0o600):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(dir=path.parent,prefix='.'+path.name+'-')
    try:
        with os.fdopen(fd,'w') as out:
            json.dump(value,out,indent=2);out.write('\n');out.flush();os.fsync(out.fileno())
        os.chmod(name,mode);os.replace(name,path)
    finally:
        if os.path.exists(name):os.unlink(name)

def checked_path(value, label):
    if not isinstance(value,str) or not SAFE_PATH.fullmatch(value) or '..' in Path(value).parts:
        raise ValueError(label+' must be an absolute path using letters, numbers, /, _, - and .')
    return Path(value)

def config_read(path):
    c=json.loads(Path(path).read_text())
    if set(c)-CONFIG_KEYS:raise ValueError('Unknown configuration fields')
    if c.get('schema')!=SCHEMA or c.get('role') not in ('core','peer'):raise ValueError('Invalid schema or role')
    root=checked_path(c['root'],'root')
    if len(root.parts)<3 or root in [Path.home(),Path('/usr/local'),Path('/opt')]:raise ValueError('Choose a dedicated application directory')
    for key in ('beam_weights','flint_weights','muse_weights','nvidia_key_file','guest_home','peer_root','peer_ssh_identity','peer_known_hosts','windows_base_disk'):
        if c.get(key):checked_path(c[key],key)
    for key in ('core_host','peer_host','core_fabric','peer_fabric'):
        if not re.fullmatch(r'[A-Za-z0-9.-]+',c.get(key,'')):raise ValueError('Invalid host field: '+key)
    for key in ('user','guest_user','fabric_interface','fabric_hca'):
        if not re.fullmatch(r'[A-Za-z0-9_-]+',c.get(key,'')):raise ValueError('Invalid field: '+key)
    if not isinstance(c['fabric_gid'],int) or not 0<=c['fabric_gid']<=255:raise ValueError('Invalid fabric GID')
    if c.get('gpu_cdi') and not re.fullmatch(r'nvidia\.com/gpu=GPU-[A-Za-z0-9-]+',c['gpu_cdi']):raise ValueError('Invalid GPU CDI')
    return c

def relative(name):
    p=PurePosixPath(name)
    if not name or p.is_absolute() or '..' in p.parts or '\\' in name:raise ValueError('Unsafe archive/manifest path')
    return p

def extract(archive, destination):
    """Only contained links; no devices, traversal, duplicate entries or overwrites."""
    destination=Path(destination);seen=set()
    with tarfile.open(archive,'r:*') as tar:
        for item in tar:
            rel=relative(item.name); target=destination/rel
            if item.name in seen:raise ValueError('Duplicate archive path')
            seen.add(item.name)
            if item.isdir():target.mkdir(parents=True,exist_ok=True);continue
            if not (item.isfile() or item.issym() or item.islnk()):raise ValueError('Unsupported archive entry: '+item.name)
            target.parent.mkdir(parents=True,exist_ok=True)
            if any(p.is_symlink() for p in [target,*target.parents] if p==destination or p.is_relative_to(destination)):raise ValueError('Archive crosses symlink')
            if target.exists() or target.is_symlink():raise ValueError('Archive would overwrite a file')
            if item.islnk():
                source=destination/relative(item.linkname)
                if item.linkname not in seen or not source.is_file() or any(p.is_symlink() for p in [source,*source.parents] if p==destination or p.is_relative_to(destination)):raise ValueError('Hard link must reference an earlier regular file in this payload')
                if not source.resolve().is_relative_to(destination.resolve()):raise ValueError('Escaping hard link refused')
                os.link(source,target,follow_symlinks=False)
            elif item.issym():
                if os.path.isabs(item.linkname):raise ValueError('Absolute symlink refused')
                resolved=(target.parent/item.linkname).resolve()
                if not resolved.is_relative_to(destination.resolve()):raise ValueError('Escaping symlink refused')
                target.symlink_to(item.linkname)
            else:
                with tar.extractfile(item) as src, target.open('xb') as dst:shutil.copyfileobj(src,dst,8*1024*1024)
                target.chmod(item.mode & 0o755) # no setuid/setgid or world-writable payload

def verify(bundle):
    bundle=Path(bundle);manifest=json.loads((bundle/'manifest.json').read_text())
    if manifest.get('schema')!=SCHEMA:raise ValueError('Unsupported bundle schema')
    for name,record in manifest['files'].items():
        relative(name);p=bundle/name
        if not p.is_file() or p.is_symlink():raise ValueError('Missing/linked bundle payload: '+name)
        if p.stat().st_size!=record['bytes'] or digest(p)!=record['sha256']:raise ValueError('Payload checksum mismatch: '+name)
    if manifest.get('models_included') is not False:raise ValueError('Unexpected model payload declaration')
    return manifest

def variables(c):
    return {'ROOT':c['root'],'USER':c['user'],'CORE_HOST':c['core_host'],'PEER_HOST':c['peer_host'],
            'CORE_FABRIC':c['core_fabric'],'PEER_FABRIC':c['peer_fabric'],'FABRIC_INTERFACE':c['fabric_interface'],
            'FABRIC_HCA':c['fabric_hca'],'FABRIC_GID':str(c['fabric_gid']),
            'BEAM_WEIGHTS':c.get('beam_weights') or c['root']+'/external-models/beam',
            'MUSE_WEIGHTS':c.get('muse_weights') or c['root']+'/external-models/muse',
            'FLINT_WEIGHTS':c.get('flint_weights') or c['root']+'/external-models/flint',
            'NVIDIA_KEY_FILE':c.get('nvidia_key_file') or c['root']+'/secrets/nvidia-api.key',
            'GUEST_HOME':c['guest_home'],'GUEST_USER':c['guest_user'],'UID':str(os.getuid()),'GID':str(os.getgid())}

def render(text,c):
    values=variables(c)
    def repl(match):
        if match[1] not in values:raise ValueError('Unknown template token: '+match[1])
        return values[match[1]]
    return TOKEN.sub(repl,text)

def requirements(c,manifest):
    missing=[]
    for key in manifest.get('required_dependencies',{}).get(c['role'],[]):
        if key not in manifest.get('dependencies',{}):missing.append(key)
    return missing

def run(args,**kw):
    # Commands contain paths and package names, never secrets. No shell interpolation.
    subprocess.run([str(v) for v in args],check=True,**kw)

def initialize(root,c):
    fleet=root/'work/autonomous-fleet-20261027';fleet.mkdir(parents=True,exist_ok=True)
    for p in [fleet/'STOP',root/'work/vm-workloads-20261028/STOP',root/'work/isaac-microduck-20261028/STOP']:
        p.parent.mkdir(parents=True,exist_ok=True);p.write_text('Fresh installation: qualify before activation.\n')
    for directory in ['secrets','state','logs','.config','.local/state','work/vm-desktop-broker-20261028','work/sphere-dashboard/native-ui-state']:
        (root/directory).mkdir(parents=True,exist_ok=True)
    (root/'secrets').chmod(0o700)
    atomic_json(root/'.config/swarm-ide/inference.json',{'model':'reflection/Beam-1.0-501B-A23B-NVFP4','provider':'local-vllm','endpoint':'http://__DGX_LOOPBACK__:8005/v1'})
    (root/'.local/state/swarm-ide').mkdir(parents=True,exist_ok=True)
    roster=fleet/'roster.json'
    if roster.exists():
        workers=json.loads(roster.read_text())['workers']
        profile=root/'runtime-profile.json'
        expected=json.loads(profile.read_text()).get('native_workers',24) if profile.exists() else 24
        if len(workers)!=expected or any(w['id'] in {f'hermes-{i:02d}' for i in range(1,7)} for w in workers):raise ValueError('Native roster differs from the release profile')
        for w in workers:
            base=fleet/'workers'/w['id']
            for name in ['workspace','inputs','reference','state/home','logs']:(base/name).mkdir(parents=True,exist_ok=True)
            p=root/'work/sphere-dashboard/native-ui-state'/(w['id']+'.token')
            p.write_text(secrets.token_urlsafe(32));p.chmod(0o600)
    atomic_json(root/'installation.json',{'schema':1,'phase':'STAGED','role':c['role'],'root':str(root),'workers_started':False,'models_included':False})

def install(bundle,c,stage_only=False):
    bundle=Path(bundle);manifest=verify(bundle);root=Path(c['root'])
    if root.exists() or root.is_symlink():raise ValueError('Destination already exists; this fresh installer never overwrites it')
    if not root.parent.is_dir():raise ValueError('Installation parent must already exist')
    if not stage_only:
        if manifest.get('missing'):raise ValueError('This release is marked incomplete')
        if platform.system()!='Linux' or platform.machine() not in {'aarch64','arm64'}:raise ValueError('Full installation requires Ubuntu 24.04 ARM64')
        release=platform.freedesktop_os_release()
        if release.get('ID')!='ubuntu' or release.get('VERSION_ID')!='24.04' or sys.version_info[:2]!=(3,12):raise ValueError('This binary release requires Ubuntu 24.04 and Python 3.12')
        import pwd
        if os.geteuid()==0 or pwd.getpwuid(os.getuid()).pw_name!=c['user']:raise ValueError('Install as the configured non-root deployment user')
        missing=requirements(c,manifest)
        if missing:raise ValueError('Missing dependency payloads: '+', '.join(missing))
        run(['docker','info'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    # Keep the final path throughout: generated files must never retain a temporary staging prefix.
    lock=root.parent/('.'+root.name+'.install.lock')
    fd=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600);os.write(fd,str(os.getpid()).encode());os.close(fd)
    try:
        root.mkdir(mode=0o700)
        atomic_json(root/'.installer-owner.json',{'schema':1,'manifest_sha256':digest(bundle/'manifest.json')})
        extract(bundle/'runtime.tar.gz',root)
        for name in manifest['templates']:
            p=root/relative(name);p.write_text(render(p.read_text(),c))
        if not stage_only:
            for key in manifest['required_dependencies'][c['role']]:
                dep=manifest['dependencies'][key]
                if dep['kind']=='docker':
                    exists=subprocess.run(['docker','image','inspect',dep['image_id']],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                    if exists.returncode:run(['docker','image','load','-i',bundle/dep['file']])
                    run(['docker','image','inspect',dep['image_id']],stdout=subprocess.DEVNULL)
                elif dep['kind'] in ('apt','platform-apt'):
                    # Cache for offline host/guest provisioning. Installing OS packages
                    # remains a separate explicit privileged phase.
                    folder='apt' if dep['kind']=='apt' else 'platform-apt'
                    shutil.copytree(bundle/folder,root/('offline-'+folder))
                elif dep['kind']=='guest':
                    target=root/'guest-payloads'/Path(dep['file']).name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(bundle/dep['file'],target)
                else:
                    target=root/relative(dep['destination']);target.mkdir(parents=True,exist_ok=True)
                    extract(bundle/dep['file'],target)
            relocate_dependencies(root,c)
        initialize(root,c)
        atomic_json(root/'site.json',c)
        atomic_json(root/'release-manifest.json',manifest,0o644)
        from services import render_services
        render_services(root,c)
        atomic_json(root/'installation.json',{'schema':1,'phase':'STAGED_SOURCE_ONLY' if stage_only else 'INSTALLED_STOPPED','role':c['role'],'root':str(root),'models_included':False,'manifest_sha256':digest(bundle/'manifest.json'),'workers_started':False})
    except BaseException:
        # Preserve this owned partial installation for inspection; never recursively delete user data.
        if root.is_dir():atomic_json(root/'installation-failure.json',{'status':'INCOMPLETE','action':'Inspect this owned directory; do not start services.'})
        raise
    finally:lock.unlink()
    return {'root':str(root),'status':'STAGED_SOURCE_ONLY' if stage_only else 'INSTALLED_STOPPED'}

def relocate_dependencies(root,c):
    """Create venv launchers afresh; dependency package directories are ARM64 snapshots."""
    for relative_env in ['work/flint-beam-routing-20261027/switchyard-venv','work/cloud-upgrade-20261028/tokenizer-venv','work/isaac-microduck-20261028/IsaacLab/.venv']:
        env=root/relative_env
        if not env.exists():continue
        python=root/'runtime/isaac-python/bin/python3.12' if 'isaac-' in relative_env else Path(sys.executable)
        run([python,'-m','venv','--without-pip',env])
        for p in env.rglob('*'):
            if p.is_file() and not p.is_symlink() and (p.suffix in {'.pth','.json','.py'} or p.parent==env/'bin') and p.stat().st_size<2*1024*1024:
                try:text=p.read_text()
                except UnicodeError:continue
                # Snapshot provenance may record build paths. Only the old deployment home is relocated.
                new=re.sub(r'/home/[^/\s\x27\x22]+/(?=(?:work|\.local|NemoClaw|openshell_))',c['root']+'/',text)
                if new!=text:p.write_text(new)

def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='command',required=True)
    init=sub.add_parser('init-config');init.add_argument('--output',required=True,type=Path);init.add_argument('--root',required=True);init.add_argument('--role',choices=['core','peer'],required=True);init.add_argument('--core-host',required=True);init.add_argument('--peer-host',required=True);init.add_argument('--core-fabric',required=True);init.add_argument('--peer-fabric',required=True);init.add_argument('--user',default=os.environ.get('USER',''))
    for cmd in ['verify','plan','install']:
        q=sub.add_parser(cmd);q.add_argument('--bundle',type=Path,default=Path(__file__).resolve().parent)
        if cmd!='verify':q.add_argument('--config',type=Path,required=True)
        if cmd=='install':q.add_argument('--stage-only',action='store_true')
    a=p.parse_args()
    if a.command=='init-config':
        if a.output.exists():raise ValueError('Refusing to overwrite configuration')
        c={k:getattr(a,k) for k in ['root','role','user','core_host','peer_host','core_fabric','peer_fabric']}
        c.update(schema=SCHEMA,fabric_interface='cx8r1',fabric_hca='mlx5_1',fabric_gid=3,beam_weights=None,flint_weights=None,muse_weights=None,peer_root=None,peer_ssh_identity=None,peer_known_hosts=None,windows_base_disk=None,gpu_cdi=None,nvidia_key_file=None,guest_user='ubuntu',guest_home='__DGX_GUEST_HOME__')
        atomic_json(a.output,c);config_read(a.output);print('Configuration created; edit model paths and GPU/fabric identity before activation.');return
    if a.command=='verify':m=verify(a.bundle);print(json.dumps({'verified_files':len(m['files']),'release_status':m['status']}));return
    c=config_read(a.config)
    if a.command=='plan':
        m=verify(a.bundle);print(json.dumps({'root':c['root'],'role':c['role'],'missing_payloads':requirements(c,m),'starts_services':False,'downloads_models':False,'changes_network':False},indent=2));return
    print(json.dumps(install(a.bundle,c,a.stage_only)))

if __name__=='__main__':
    try:main()
    except (ValueError,RuntimeError,OSError,subprocess.CalledProcessError) as exc:
        print('Installer stopped: '+str(exc),file=sys.stderr);sys.exit(1)
