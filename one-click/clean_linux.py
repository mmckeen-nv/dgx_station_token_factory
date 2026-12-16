"""Station-side clean install actions. Runs unprivileged on core and peer."""
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import uuid

HOLDS = ['autonomous-fleet-20261027/STOP', 'vm-workloads-20261028/STOP',
         'isaac-microduck-20261028/STOP']
WINDOWS = 'work/windows-fleet-20261030'


def profile(cfg, role):
    user, peer = cfg['peer_ssh'].split('@')
    site = dict(schema=1, user=user, role=role, peer_host=peer,
                core_host=cfg['core_host'], core_fabric=cfg['core_fabric'],
                peer_fabric=cfg['peer_fabric'], peer_root=cfg['peer']['root'],
                guest_user='ubuntu', guest_home='/home/ubuntu', flint_weights=None,
                peer_ssh_identity=None, peer_known_hosts=None, nvidia_key_file=None,
                windows_base_disk=cfg['windows_base_disk'])
    for key in ['root','beam_weights','fabric_interface','fabric_hca','fabric_gid','gpu_cdi']:
        site[key]=cfg[role][key]
    if role=='core':
        site['peer_ssh_identity']=site['root']+'/secrets/windows-vnc'
        site['peer_known_hosts']=site['root']+'/secrets/windows-known-hosts'
    site['muse_weights']=cfg['core']['muse_weights'] if role=='core' else None
    for k,v in site.items():
        if k in ('peer_ssh_identity','peer_known_hosts','guest_home','peer_root','root','beam_weights','muse_weights','windows_base_disk'):
            if v is None and k in ('peer_ssh_identity','peer_known_hosts','muse_weights'): continue
            if not re.fullmatch(r'/[a-zA-Z0-9_./-]+', v) or '..' in Path(v).parts or len(Path(v).parts)<3:
                raise ValueError('Invalid absolute path for '+k)
        elif k=='gpu_cdi':
            if not re.fullmatch(r'nvidia\.com/gpu=GPU-[a-fA-F0-9-]{36}',v):
                raise ValueError('Choose the GB300 CDI by UUID')
        elif isinstance(v,str) and not re.fullmatch(r'[a-zA-Z0-9_.-]+',v):
            raise ValueError('Invalid site field '+k)
    if site['core_host']==peer or site['core_fabric']==site['peer_fabric']:
        raise ValueError('Core and peer must be different')
    return site


def run(*args,**kw):
    return subprocess.run(list(map(str,args)),check=True,**kw)


def save(path,obj):
    tmp=path.with_suffix('.new')
    with tmp.open('x') as stream:
        json.dump(obj,stream)
    tmp.replace(path)


def fingerprint(path):
    s=path.lstat()
    if path.is_symlink() or not path.is_file(): raise ValueError('Invalid hold')
    return [s.st_ino, s.st_mtime_ns, hashlib.sha256(path.read_bytes()).hexdigest()]


def holds(root, release=False):
    receipt=root/'state/installer-holds.json'
    paths=[root/'work'/p for p in HOLDS]
    if (root/'site.json').is_file() and json.loads((root/'site.json').read_text())['role']=='core':
        paths.append(root/WINDOWS/'deployment-state.json')
    if not release:
        if receipt.exists(): return
        for path in paths:
            if path.name=='STOP' and path.read_text()!='Fresh installation: qualify before activation.\n':
                raise ValueError('Unexpected hold')
            if path.name!='STOP' and json.loads(path.read_text())!=dict(start_workers=False,status='AWAITING_WINDOWS_PROVISIONING'):
                raise ValueError('Unexpected Windows hold')
        save(receipt,{str(p):fingerprint(p) for p in paths})
        return
    before=json.loads(receipt.read_text())
    if before!={str(p):fingerprint(p) for p in paths} or any((root/p).exists() for p in
            ['work/autonomous-fleet-20261027/DRAIN',WINDOWS+'/STOP','state/PAUSE']):
        raise ValueError('Operator pause or changed hold. Inspect before commissioning')
    for path in paths:
        if path.name=='STOP':path.unlink()
        else:save(path,dict(start_workers=True,status='COMMISSIONED'))
    receipt.rename(receipt.with_suffix('.released'))


def units(root,site):
    # The stock desktop tunnel maps six loopback VNC displays on the peer.
    if site['role']!='core': return
    folder=root/'components/operator-lan'
    target=root/'services'
    host=site['core_host']
    monitoring=root/'components/monitoring/linux'
    run('python3','-m','venv',monitoring/'.venv')
    run(monitoring/'.venv/bin/pip','install','prometheus-client')
    template=(monitoring/'swarm-metrics.service').read_text()
    text=template.replace('%h/work/linux-grafana-20261124',str(monitoring))
    text=text.replace('[Service]','[Service]\nEnvironment=SWARM_WORK_ROOT='+str(root/'work'))
    (target/'swarm-metrics.service').write_text(text)
    compose=monitoring/'compose.yaml'
    compose.write_text(compose.read_text().replace('http://localhost:3110','https://'+host+':24400'))
    if not (folder/'operator.sqlite3').exists():
        run(sys.executable, 'operator_auth.py','password',cwd=folder)
    run(sys.executable,'gateway.py','linux',host,'--redirect-overview','--output','Caddyfile',cwd=folder)
    run('caddy','validate','--config','Caddyfile',cwd=folder)
    for name,command in [('operator-auth','/usr/bin/python3 operator_auth.py serve linux '+host),
                         ('operator-lan',shutil.which('caddy')+' run --config Caddyfile')]:
        (target/('tokenfactory-'+name+'.service')).write_text(
            '[Unit]\nDescription=Token Factory '+name+'\n[Service]\nWorkingDirectory='+str(folder)+
            '\nExecStart='+command+'\nRestart=on-failure\nUMask=0077\n[Install]\nWantedBy=default.target\n')


def guests(root, site, seed):
    base=Path(site['windows_base_disk'])
    if site['role']!='peer':raise ValueError('Expected peer')
    metadata=json.loads(subprocess.check_output(['qemu-img','info','--output=json',base]))
    if metadata['format']!='qcow2' or metadata.get('backing-filename'):
        raise ValueError('Supply a standalone generalized Windows ARM qcow2')
    for n,item in enumerate(seed,1):
        ident=f'windows-{n:02d}'
        if item['id']!=ident:raise ValueError('Unexpected Windows identity')
        folder=root/'work/windows-vms-20261030'/f'win-{n:02d}'
        folder.mkdir(parents=True,exist_ok=True)
        disc=folder/'seed/SWARM'
        disc.mkdir(parents=True,exist_ok=True)
        conf=disc/'instance.json'
        if conf.exists() and json.loads(conf.read_text())!=item:raise ValueError('Foreign VM identity')
        save(conf,item)
        for name in ['bootstrap.ps1','heartbeat.ps1']:
            shutil.copyfile(root/WINDOWS/name,disc/name)
        (disc/'data').mkdir(exist_ok=True)
        save(disc/'data/project.json',dict(workload=item['name'],brief=item['brief']))
        if n in (3,4):
            run(sys.executable,root/'components/assignments/fetch_inputs.py',
                'terrain' if n==3 else 'esol',disc/'data')
        if not (folder/'disk.qcow2').exists():
            run('qemu-img','create','-f','qcow2','-F','qcow2','-b',base,folder/'disk.qcow2')
        if not (folder/'vars.fd').exists():shutil.copyfile('/usr/share/AAVMF/AAVMF_VARS.ms.fd',folder/'vars.fd')
        (folder/'tpm').mkdir(exist_ok=True)
        if not (folder/'seed.iso').exists():
            run('genisoimage','-quiet','-J','-R','-V','SWARMSEED','-o',folder/'seed.tmp',folder/'seed')
            (folder/'seed.tmp').rename(folder/'seed.iso')
        identity=folder/'identity.json'
        if not identity.exists():save(identity,dict(uuid=str(uuid.uuid4()),mac='52:54:00:'+secrets.token_bytes(3).hex(':')))
        props=json.loads(identity.read_text())
        display=str(20+n)
        qemu=('qemu-system-aarch64 -name '+ident+' -uuid '+props['uuid']+
            ' -machine virt,gic-version=3 -accel kvm -cpu host -smp 4 -m 16384'
            ' -drive if=pflash,format=raw,readonly=on,file=/usr/share/AAVMF/AAVMF_CODE.ms.fd'
            ' -drive if=pflash,format=raw,file=vars.fd -drive if=none,id=system,format=qcow2,file=disk.qcow2'
            ' -device nvme,drive=system,serial=WINARM'+str(n)+' -device ramfb -device qemu-xhci'
            ' -device usb-kbd -device usb-tablet -drive if=none,id=seed,format=raw,media=cdrom,readonly=on,file=seed.iso'
            ' -device usb-storage,drive=seed -netdev user,id=net0 -device virtio-net-pci,netdev=net0,romfile=,mac='+props['mac']+
            ' -chardev socket,id=chrtpm,path=swtpm.sock -tpmdev emulator,id=tpm0,chardev=chrtpm'
            ' -device tpm-tis-device,tpmdev=tpm0 -display none -vnc localhost:'+display+' -monitor none')
        tpm='swtpm socket --tpm2 --tpmstate dir=tpm --ctrl type=unixio,path=swtpm.sock,mode=0600 --flags not-need-init'
        dest=Path('/etc/systemd/system')
        if not (dest/f'swarm-windows-arm-{n:02d}.service.d/80-token-factory-egress.conf').is_file():
            raise ValueError('Missing scoped guest network policy')
        names=['swarm-windows-'+k+f'-{n:02d}.service' for k in ('tpm','arm')]
        for name,cmd in zip(names,[tpm,qemu]):
            dep='' if cmd==tpm else 'Requires='+names[0]+'\nAfter='+names[0]+'\n'
            pre='ExecStartPre=/usr/bin/rm -f swtpm.sock\n' if cmd==tpm else 'ExecStartPre=/usr/bin/timeout 15 bash -c "until test -S swtpm.sock; do sleep 0.1; done"\n'
            text='[Unit]\n'+dep+'[Service]\nUser='+site['user']+'\nSupplementaryGroups=kvm\nWorkingDirectory='+str(folder)+'\nUMask=0077\n'+pre+'ExecStart=/usr/bin/'+cmd+'\n[Install]\nWantedBy=default.target\n'
            path=dest/name
            if path.exists() and path.read_text()!=text.replace('WantedBy=default.target','WantedBy=multi-user.target'):raise ValueError('Foreign unit '+name)
            local=folder/name
            local.write_text(text.replace('WantedBy=default.target','WantedBy=multi-user.target'))
            if not path.exists():
                run('sudo','-n','install','-m','0644',local,path)
        run('sudo','-n','systemctl','daemon-reload')
        run('sudo','-n','systemctl','enable','--now',names[1])


if __name__=='__main__':
    os.umask(0o077)
    action,location=sys.argv[1:]
    root=Path(location)
    site=json.loads((root/'site.json').read_text())
    if action=='guests':guests(root,site,json.load(sys.stdin))
    elif action=='units':units(root,site)
    elif action in ('capture','release'):holds(root,action=='release')
    else:raise ValueError('Unknown clean installation phase')
