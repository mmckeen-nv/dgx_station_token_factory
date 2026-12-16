"""Render a platform's release into a new directory using a private site profile."""
import argparse
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import tempfile
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
MARKER = re.compile(r'__DGX_([A-Z0-9_]+?)__')
HOSTS = {'CORE_HOST','PEER_HOST','HOST_BRIDGE','WINDOWS_HOST','AEC_GATEWAY','AEC_ADDRESS',
         'CFD_GATEWAY','CFD_ADDRESS','QEMU_GATEWAY','CONTAINER_GATEWAY','PEER_FABRIC_HOST'}
PATHS = {'LINUX_HOME','GUEST_HOME','OPT_ROOT','STATE_ROOT','SERVICE_ROOT','WINDOWS_USER_MOUNT',
         'CORE_CONTROL_SOCKET','WINDOWS_CONTROL_SOCKET'}
USERS = {'CORE_USER','GUEST_USER','AEC_USER','CFD_USER','AEC_VM','CFD_VM','AEC_SWITCH','CFD_SWITCH',
         'WINDOWS_COMPUTER','AEC_COMPUTER','CFD_COMPUTER'}


def values(settings, root, isolated):
    loop = str(ipaddress.IPv4Address(0x7f000001))
    vals = {'LOOPBACK':loop, 'LOOPBACK_REGEX2':loop.replace('.',r'\\.'), 'ANY_ADDRESS':loop if isolated else str(ipaddress.IPv4Address(0)),
            'BROADCAST':str(ipaddress.IPv4Address(0xffffffff)), 'LOCAL_CLIENT_TAG':secrets.token_hex(16)}
    if isolated:
        vals.update({k:'localhost' for k in HOSTS})
        vals.update({k:'local-demo' for k in USERS})
        vals.update({k:str(root/k.lower()) for k in PATHS})
        vals.update(LINUX_HOME=str(root), SERVICE_ROOT=str(root/'srv'), OPT_ROOT=str(root/'opt'),
                    STATE_ROOT=str(root/'state'), GPU_UUID='GPU-absent', CLOUD_ORIGIN='https://disabled.invalid')
    for key,val in settings.items():
        if not isinstance(val,str) or not val:
            raise ValueError('A nonempty string is required for '+key)
        if key in HOSTS:
            valid = bool(re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?',val))
        elif key in PATHS:
            valid = bool(re.fullmatch(r'/[A-Za-z0-9_./-]+',val)) and '..' not in Path(val).parts
        elif key in USERS:
            valid = bool(re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]*',val))
        elif key=='GPU_UUID':
            valid=bool(re.fullmatch(r'GPU-[a-fA-F0-9-]{36}',val))
        elif key=='CLOUD_ORIGIN':
            uri=urlsplit(val)
            valid=bool(re.fullmatch(r'https://[a-zA-Z0-9.-]+(?::[0-9]+)?',val)) and bool(uri.hostname)
        else:
            raise ValueError('Unknown site setting '+key)
        if not valid:
            raise ValueError('Invalid site setting '+key)
        vals[key]=val
    for key in ('CORE_USER','GUEST_USER'):
        if key in vals:
            vals[key+'_AT']=vals[key]+'@'
    return vals


def components(platform):
    for path in sorted((HERE/'components').rglob('*')):
        if not path.is_file() or '__pycache__' in path.parts:
            continue
        rel = path.relative_to(HERE/'components')
        if rel.parts[0] == 'guests' and platform != 'windows':
            continue
        if rel.parts[0] == 'linux-kit' and platform != 'linux':
            continue
        if rel.parts[0] == 'monitoring' and rel.parts[1] != platform:
            continue
        yield path


def entries(platform):
    names=json.loads((HERE/'files.json').read_text())[platform]
    for name in names:
        if Path(name).is_absolute() or '..' in Path(name).parts:
            raise ValueError('Invalid release member')
        rel=Path(name)
        path=HERE/platform/rel
        if not path.exists():
            path=HERE/'shared'/rel
        # Linux and WSL mount the same solver sources under different roots.
        if platform=='windows' and rel.parts[:2] == ('opt','lab-tools') and not path.exists():
            path=HERE/'shared/work'/Path(*rel.parts[2:])
        if platform=='windows' and rel.parts[0]=='work':
            rel=Path('srv/source/snapshot')/rel
        yield path,rel
        if 'fusion-pulse-lab/presentation/' in name and rel.name in ('equilibrium_orbits.py','render_live.py'):
            yield path,rel.parent.parent/'coupling/presentation'/rel.name
    if platform == 'windows':
        yield HERE/'shared/work/flint-beam-routing-20261027/swarm_pacing.py', Path('opt/swarm_pacing.py')
    if platform == 'linux':
        for name in ('compare_pressure.py','check_mesh.py','solve_summary.py','media-manifest.json'):
            yield HERE/'components/guests/windows-cfd-pilot'/name, Path('work/airfoil-lab/tools')/name
    labs = HERE/'components/field-labs'
    supervisor = 'opt' if platform == 'windows' else 'work/autonomous-fleet-20261027'
    yield labs/'field.py', Path('work/fleet-project-work-20261027/field_baseline.py')
    yield labs/'field_assignment.py', Path(supervisor)/'field_assignment.py'
    if platform == 'windows':
        for name in ('field.py','field.html'):
            yield labs/name, Path('opt/lab-tools/field-labs')/name
    # When staged as a standalone city-radio toolkit the sealers are siblings.
    yield (HERE/'components/labs/6g-network-planning-20261208/seal_placement.py',
           Path('components/labs/6g-city-propagation-20261119/source/seal_placement.py'))
    for path in components(platform):
        yield path,path.relative_to(HERE)


def render(platform, destination, settings=None, isolated=False):
    if isolated and settings:
        raise ValueError('Isolated releases cannot take site overrides')
    dest=destination.expanduser().resolve()
    if dest.exists():
        raise ValueError('Use a fresh release directory. Already exists: '+str(dest))
    dest.parent.mkdir(parents=True,exist_ok=True)
    vals=values(settings or {},dest,isolated)
    written={}
    tmp=Path(tempfile.mkdtemp(dir=dest.parent,prefix='.release-'))
    try:
        for source,rel in entries(platform):
            data=source.read_bytes()
            if b'__DGX_' in data:
                try:
                    data=MARKER.sub(lambda m:vals[m[1]],data.decode('utf-8')).encode()
                except KeyError as e:
                    raise ValueError(f'Missing site setting {e.args[0]} for {rel}') from e
            target=tmp/rel
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(data)
            target.chmod(0o755 if source.suffix in ('.sh','.cmd') or data.startswith(b'#!') else 0o644)
            written[str(rel)]=hashlib.sha256(data).hexdigest()
        (tmp/'release.json').write_text(json.dumps({'platform':platform,'isolated':isolated,'files':written},indent=2))
        tmp.rename(dest)
    finally:
        if tmp.exists():shutil.rmtree(tmp)
    return len(written)


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('platform',choices=('linux','windows'))
    cli.add_argument('destination', type=Path, nargs='?')
    cli.add_argument('--list-settings', action='store_true', help='Print a blank site profile for this release')
    group=cli.add_mutually_exclusive_group()
    group.add_argument('--isolated',action='store_true',help='Use disposable loopback settings for UI verification')
    group.add_argument('--site',type=Path,help='Private JSON object of site settings')
    opts=cli.parse_args()
    if opts.list_settings:
        keys = set()
        builtins = set(values({}, Path.cwd(), False))
        for source, _ in entries(opts.platform):
            data = source.read_bytes()
            if b'__DGX_' in data:
                keys.update(MARKER.findall(data.decode('utf-8')))
        print(json.dumps({k.removesuffix('_AT'): '' for k in sorted(keys-builtins)},indent=2))
        return
    if not opts.destination or not (opts.site or opts.isolated):
        cli.error('Choose a destination and --site or --isolated')
    settings=json.loads(opts.site.read_text(encoding='utf-8-sig')) if opts.site else {}
    count=render(opts.platform,opts.destination,settings,opts.isolated)
    print(f'Rendered {count} release files into {opts.destination}')

if __name__=='__main__':
    main()
