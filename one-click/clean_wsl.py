"""Build a dedicated Ubuntu ARM64 WSL fleet from the release, never from a live distro."""
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
from urllib.parse import urlsplit

from install_runtime import materialize, file_at

OPT=Path('/opt/tokenfactory')
SERVICE=Path('/srv/tokenfactory')
STATE=Path('/var/lib/tokenfactory')
BASE=Path('/var/lib/tokenfactory-install')
MODEL=Path('/root/.cache/huggingface/GLM-5.3-Flash-NVFP4')


def settings(cfg, computer, mount, gpu):
    host=urlsplit(cfg['url']).hostname
    values=dict(WINDOWS_COMPUTER=computer,WINDOWS_HOST=host,WINDOWS_USER_MOUNT=mount,
                CORE_HOST=host,PEER_HOST=host,HOST_BRIDGE=host,CONTAINER_GATEWAY=host,
                QEMU_GATEWAY=host,CORE_USER='tokenfactory',GUEST_USER='ubuntu',GUEST_HOME='/home/ubuntu',
                LINUX_HOME=str(SERVICE),SERVICE_ROOT=str(SERVICE),STATE_ROOT=str(STATE),OPT_ROOT=str(OPT),
                CORE_CONTROL_SOCKET=str(SERVICE/'state/core.sock'),WINDOWS_CONTROL_SOCKET=str(SERVICE/'state/windows.sock'),
                CLOUD_ORIGIN=cfg.get('cloud_origin') or 'https://disabled.invalid',GPU_UUID=gpu)
    for guest in cfg['guests']:
        for key in ('gateway','address','name','switch','user','computer'):
            values[guest['role'].upper()+'_'+('VM' if key=='name' else key.upper())]=guest[key]
    return values


def run(*cmd,**kw):
    subprocess.run(list(map(str,cmd)),check=True,**kw)


def verify_model(source, manifest, expected, dest):
    raw=manifest.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=expected.lower(): raise ValueError('Wrong model manifest')
    files=json.loads(raw)
    for key in ('config.json','model.safetensors.index.json','tokenizer.json'):
        if key not in files: raise ValueError('Incomplete model manifest')
    dest.mkdir(parents=True,exist_ok=True)
    for key,digest in files.items():
        if not re.fullmatch(r'[A-Za-z0-9_-][A-Za-z0-9._-]*',key) or not re.fullmatch('[a-f0-9]{64}',digest):
            raise ValueError('Invalid model manifest entry')
        path=dest/key
        incoming=path.with_suffix(path.suffix+'.incoming')
        if path.is_symlink() or incoming.is_symlink():raise ValueError('Linked model path refused')
        if not path.exists():
            shutil.copyfile(source/key,incoming)
        candidate=path if path.exists() else incoming
        with candidate.open('rb') as f:
            if hashlib.file_digest(f,'sha256').hexdigest()!=digest:
                raise ValueError('Incorrect model file '+key)
        if candidate!=path: incoming.replace(path)
    shards=set(json.loads((dest/'model.safetensors.index.json').read_text())['weight_map'].values())
    if not shards or not shards.issubset(files) or any(not s.endswith('.safetensors') for s in shards):
        raise ValueError('Unverified model shards')
    return dict(manifest_sha256=expected,shards=len(shards),files=len(files))


def install(cfg, computer, mount, gpu, export, model):
    if os.geteuid()!=0 or os.uname().machine!='aarch64' or sys.version_info[:2]!=(3,12):
        raise ValueError('Expected fresh Ubuntu 24.04 ARM64 WSL as root')
    if Path('/sys/module/page_reporting/parameters/page_reporting_order').read_text().strip()!='9':
        raise ValueError('Medium WSL page profile required')
    if (SERVICE/'state/PAUSE').exists():raise ValueError('Operator pause')
    release=BASE/'release'
    params=settings(cfg,computer,mount,gpu)
    owner=hashlib.sha256(json.dumps(params,sort_keys=True).encode()).hexdigest()
    if not BASE.exists():
        if any(p.exists() for p in (OPT,SERVICE,STATE,MODEL)):raise ValueError('Occupied WSL distribution')
        BASE.mkdir(mode=0o700)
        (BASE/'owner').write_text(owner)
    if (BASE/'owner').read_text()!=owner:raise ValueError('Wrong distribution or profile')
    def phase(name,action):
        stamp=BASE/(name+'.done')
        if not stamp.exists():
            print('WSL',name,flush=True)
            action()
            stamp.touch()
    if not release.exists():materialize.render('windows',release,params)
    def code():
        for name,digest in json.loads((release/'release.json').read_text())['files'].items():
            src=release/name
            if not src.resolve().is_relative_to(release) or hashlib.sha256(src.read_bytes()).hexdigest()!=digest:
                raise ValueError('Changed release member')
            prefix,relative=name.split('/',1)
            target={'opt':OPT,'srv':SERVICE}.get(prefix)
            if target:
                target.mkdir(exist_ok=True,parents=True)
                file_at(target,relative,src.read_bytes(),src.stat().st_mode & 0o755)
        for name in ['logs','outputs/catalog','state/factory-worker-control','private-routing']:
            (SERVICE/name).mkdir(parents=True,exist_ok=True)
        for role in ('aec','cfd'):
            private=Path('/etc/tokenfactory-'+role)
            private.mkdir(mode=0o700,exist_ok=True)
            token=private/'guest-token'
            if not token.exists():file_at(private,'guest-token',secrets.token_hex(32).encode(),0o600)
            guest=release/'components/guests'/('windows-'+role+'-pilot')
            if role=='cfd':shutil.copyfile(guest/'brief.txt',private/'tools.txt')
            shutil.copyfile(guest/(role+'-guest-broker.service'),'/etc/systemd/system/'+role+'-guest-broker.service')
        shutil.copytree(SERVICE/'deployment-units','/etc/systemd/system',dirs_exist_ok=True)
        run('systemctl','daemon-reload')
    phase('code',code)
    def setup():
        run('bash',SERVICE/'install-harnesses.sh')
        for executable in ['node','npm','npx']:
            target=Path('/usr/local/bin')/executable
            src=OPT/'node-v24.11.1-linux-arm64/bin'/executable
            if not target.exists():target.symlink_to(src)
            if target.resolve()!=src.resolve():raise ValueError('Conflicting Node installation')
        run('python3','-m','venv',OPT/'cpu-venv')
        run(OPT/'cpu-venv/bin/pip','install','numpy','scipy','matplotlib','pillow','requests','pandas','pyyaml','torch','trimesh','shapely','pyproj','networkx','scikit-learn','duckdb','plotly','qiskit','qiskit-aer')
        run('bash',SERVICE/'install-science.sh')
    phase('harnesses',setup)
    phase('workers',lambda:run(sys.executable,SERVICE/'prepare-workers.py',release/'components/assignments'))
    def configure():
        run(sys.executable,SERVICE/'configure-workers.py',env=dict(os.environ,DGX_MODEL_ID='glm-5.3-flash-nvfp4'))
        for name in ('fusion-pulse-lab','automotive-factory'):
            folder=SERVICE/'source/snapshot/work'/name
            if not folder.exists():shutil.copytree(OPT/'lab-tools'/name,folder)
        run(sys.executable,SERVICE/'prepare-lab-tools.py')
        identity=OPT/'lab-tools/worker-identity'
        identity.mkdir(exist_ok=True)
        (identity/'passwd').write_text('worker:x:1000:1000:worker:/home/worker:/bin/bash\n')
        (identity/'group').write_text('worker:x:1000:\n')
        path=STATE/'workers/ubuntu-05/fusion-equilibria'
        path.mkdir(exist_ok=True)
        os.chown(path,1000,1000)
    phase('worker-settings',configure)
    def engine():
        folder=OPT/'staging/glm53-mtp'
        image=re.search(r'^image=(vllm/vllm-openai@sha256:[a-f0-9]{64})$',(folder/'serve.sh').read_text(),re.M)[1]
        run('gcc',folder/'check_cuda.c','-o',folder/'check_cuda','-ldl')
        run('docker','pull',image)
        run('docker','run','--rm','--gpus','device='+gpu,'-e','CUDA_VISIBLE_DEVICES='+gpu,
            '-v',str(folder/'check_cuda')+':/check:ro','--entrypoint','/check',image,gpu)
        proof=verify_model(model,model/'weights.json',cfg['modelManifestSha256'],MODEL)
        file_at(folder,'verified.json',json.dumps(proof).encode(),0o600)
    phase('engine',engine)
    network=dict(bind='localhost',allowed_hosts=[params['WINDOWS_HOST']])
    file_at(SERVICE,'config/network.json',json.dumps(network).encode(),0o600)
    source=(release/'srv/dev_host.py').read_text()
    source=source.replace("HTTPConnection('"+params['WINDOWS_HOST']+"',3311,timeout=20)",
        "HTTPConnection(__import__('subprocess').check_output(['/usr/sbin/ip','route','show','default'],text=True).split()[2],18116,timeout=20)")
    file_at(SERVICE,'dev_host.py',source.encode())
    monitoring=release/'components/monitoring/windows'
    shutil.copytree(monitoring,export/'monitoring',dirs_exist_ok=True)
    text=(monitoring/'collect_wsl.py').read_text().replace("Path('/mnt/c/tools/swarm-grafana/spool')","Path("+repr(str(export/'monitoring/spool'))+")")
    file_at(OPT,'grafana-collect.py',text.encode())
    shutil.copyfile(monitoring/'station-collector.service','/etc/systemd/system/station-collector.service')
    run('systemctl','daemon-reload')
    for name in ['guests','operator-lan']:
        shutil.copytree(release/'components'/name,export/name,dirs_exist_ok=True)
    for role in ('aec','cfd'):
        private=export/'guests'/('windows-'+role+'-pilot')/'private'
        private.mkdir(exist_ok=True)
        shutil.copyfile('/etc/tokenfactory-'+role+'/guest-token',private/'guest-token')
    shutil.copyfile(STATE/'roster.json',export/'operator-lan/roster.json')
    shutil.copyfile(release/'components/assignments/media/cliff-house/cliff_house_FREECAD_MASTER.FCStd',export/'house.FCStd')
    config=(SERVICE/'config/switchyard.toml').read_text()
    sections=re.split(r'(?m)(?=^\[)',config)
    (export/'local.toml').write_text(''.join(s for s in sections if not s.startswith('[') or
        s.splitlines()[0] in ('[llm_clients.glm]','[targets.glm]','[routes.glm]')))


if __name__=='__main__':
    site,computer,mount,gpu,export,model=sys.argv[1:]
    install(json.loads(Path(site).read_text(encoding='utf-8-sig')),computer,mount,gpu,Path(export),Path(model))
