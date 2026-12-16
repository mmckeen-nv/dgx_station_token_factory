"""Install only into a new, stopped, launcher-owned site. No live updater."""
from pathlib import Path
from urllib.parse import urlsplit
import argparse
import hashlib
import ipaddress
import json
import os
import re
import sys
import tempfile

HERE = Path(__file__).resolve().parent
RUNTIME = next(p for p in (HERE/'runtime', HERE.parent/'runtime') if (p/'materialize.py').exists())
sys.path.insert(0, str(RUNTIME))
import materialize


def digest(data):
    return hashlib.sha256(data).hexdigest()


def file_at(root, name, data, mode=0o644):
    root = root.resolve(strict=True)
    path = root / name
    if not path.resolve().is_relative_to(root) or path.is_symlink():
        raise ValueError(f'Unsafe installation path {path}')
    if path.exists() and path.read_bytes() == data:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as tmp:
        tmp.write(data)
    tmp_path=Path(tmp.name)
    try:
        tmp_path.chmod(mode)
        os.replace(tmp_path,path)
    finally:
        tmp_path.unlink(missing_ok=True)


def windows(cfg, opt, service, state, mount, gpu):
    """Refresh the code in generalized WSL media. Keep site config, weights and data."""
    for root in (opt,service,state):
        if not root.is_absolute() or root.is_symlink() or root == Path('/') or not root.is_dir():
            raise ValueError(f'Bad clean image root: {root}')
    if (service/'state/PAUSE').exists():
        raise ValueError('Deployment paused by operator')
    address = ipaddress.IPv4Address(urlsplit(cfg['url']).hostname)
    if address.is_loopback or address.is_unspecified or address.is_multicast:
        raise ValueError('Fleet URL requires the Station LAN address')
    # The cloud origin is a media setting even when cloud routing is disabled.
    old=(service/'external_routing.py').read_text()
    match=re.search(r"""(?m)^URL=['"](https://[^/'"]+)/v1/chat/completions""",old)
    cloud=cfg.get('cloud_origin') or (match[1] if match else 'https://disabled.invalid')
    if cfg.get('inference',{}).get('api_key') and not match and 'cloud_origin' not in cfg and not cfg['inference'].get('base_url'):
        raise ValueError('Set cloud_origin for provider enrollment')
    settings=dict(SERVICE_ROOT=str(service),STATE_ROOT=str(state),OPT_ROOT=str(opt),
                  WINDOWS_USER_MOUNT=mount,WINDOWS_HOST=str(address),CORE_HOST=str(address),CLOUD_ORIGIN=cloud,GPU_UUID=gpu)
    vals=materialize.values(settings,service,False)
    files={}
    for src,rel in materialize.entries('windows'):
        if rel.parts[0] not in ('opt','srv'):continue
        # Update the broker and UI with the launcher. Do not replace host enrollment
        # records, model units, extensions, tool binaries or private config.
        if not (str(rel) in {'opt/model_broker.py','opt/broker_transport.py','opt/desktop_turn.py',
                              'opt/aec_guest_broker.py','opt/cfd_guest_gateway.py','opt/cfd_station_gateway.py',
                              'srv/station_relay.py','srv/external_routing.py','srv/model_registry.py'} or
                str(rel).startswith('srv/source/snapshot/work/sphere-dashboard/public/')):
            continue
        data=src.read_bytes()
        if b'__DGX_' in data:
            data=materialize.MARKER.sub(lambda m:vals[m[1]],data.decode()).encode()
        if rel.suffix=='.py':compile(data,str(rel),'exec')
        files[rel]=data
    network=service/'config/network.json'
    config=json.loads(network.read_text()) if network.exists() else {}
    config.update(bind='0.0.0.0',allowed_hosts=[str(address)])
    files[Path('srv/config/network.json')]=json.dumps(config,indent=2).encode()
    for rel,data in files.items():
        file_at(opt if rel.parts[0]=='opt' else service,rel.relative_to(rel.parts[0]),data,
                0o600 if rel.name=='network.json' else 0o644)
    file_at(service,'installation-code.json',json.dumps({str(k):digest(v) for k,v in files.items()},sort_keys=True).encode())
    print('Installed and checked',len(files),'Windows runtime files')


def linux(root, release, role):
    root=root.resolve(strict=True)
    receipt=json.loads((root/'installation.json').read_text())
    owner=json.loads((root/'.installer-owner.json').read_text())
    if (not owner.get('manifest_sha256') or owner['manifest_sha256']!=receipt.get('manifest_sha256')
        or receipt.get('phase')!='INSTALLED_STOPPED' or receipt.get('role')!=role
        or Path(receipt['root']).resolve()!=root):
        raise ValueError('Require a stopped installation with matching ownership')
    manifest=json.loads((release/'release.json').read_text())
    if manifest['platform']!='linux' or manifest['isolated']:
        raise ValueError('Expected a site-rendered Linux release')
    for name,sha in manifest['files'].items():
        path=release/name
        if not path.resolve().is_relative_to(release.resolve()) or digest(path.read_bytes())!=sha:
            raise ValueError('Rendered file changed: '+name)
    for name in manifest['files']:
        src=release/name
        file_at(root,name,src.read_bytes(),src.stat().st_mode & 0o755)
    file_at(root,'installation-code.json',(release/'release.json').read_bytes())
    print('Installed and checked',len(manifest['files']),'Linux runtime files')


if __name__=='__main__':
    if sys.argv[1]=='windows':
        _,_,profile,opt,service,state,mount,gpu=sys.argv
        windows(json.loads(Path(profile).read_text(encoding='utf-8-sig')),Path(opt),Path(service),Path(state),mount,gpu)
    elif sys.argv[1]=='linux':
        _,_,root,release,role=sys.argv
        linux(Path(root),Path(release),role)
    else:
        raise SystemExit('Unknown platform')
