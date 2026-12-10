"""Deploy a locked Linux build kit on a dedicated core and peer."""
import concurrent.futures
import fcntl
import hashlib
import json
from pathlib import Path
import re
import shlex
import subprocess

from commission import write_json
from fleet_options import validate, PRESETS, NOTICE
from enroll_fleet import controller, provider, commission, health, check_models
import pwd
from fleet_verify import expected, verify, workload_tools

ROLES=('peer','core')


def command(args, **kwargs):
    return subprocess.run([str(x) for x in args],check=True,**kwargs)


class Node:
    def __init__(self,role,cfg,ssh_args):
        self.role=role
        self.cfg=cfg
        self.ssh=ssh_args if role=='peer' else []
        for k in ('kit','cache','site','overlay'):
            if not re.fullmatch(r'/[a-zA-Z0-9/._-]+',cfg[k]) or '..' in Path(cfg[k]).parts:
                raise ValueError(f'{role}.{k} needs an absolute path')
        for k in ('kit_sha256','overlay_sha256','site_sha256'):
            if not re.fullmatch(r'[a-f0-9]{64}',cfg[k]):
                raise ValueError('Invalid lock for '+k)

    def run(self,*args,capture=False):
        args=list(map(str,args))
        cmd=self.ssh+[shlex.join(args)] if self.ssh else args
        return command(cmd,stdout=subprocess.PIPE if capture else None,text=True).stdout

    def kit(self,action,*args):
        self.run('python3',self.cfg['kit']+'/kit.py',action,*args)

    def tool(self,name,*args,privileged=False):
        self.run(*(['sudo','-n'] if privileged else []),'python3',self.cfg['cache']+'/'+name+'.py','--config',self.cfg['site'],*args)

    def overlay(self,operation):
        self.run('bash',self.cfg['overlay'],operation,self.cfg['site'])

    def inspect(self):
        c=self.cfg
        for path,expected in [(c['kit']+'/SHA256SUMS',c['kit_sha256']),(c['overlay'],c['overlay_sha256']),(c['site'],c['site_sha256'])]:
            got=self.run('sha256sum',path,capture=True).split()[0]
            if got!=expected:raise ValueError('Digest mismatch on '+self.role+': '+path)
        self.run('sh','-ec','cd "$1" && sha256sum --quiet -c SHA256SUMS','verify',c['kit'])
        self.kit('verify')
        site=json.loads(self.run('cat',c['site'],capture=True))
        if site['role']!=self.role or not Path(site['root']).is_absolute():raise ValueError('Site role/root mismatch')
        self.root=site['root']
        if self.role=='core' and site['user']+'@'+site['peer_host'] != self.cfg['expected_peer']:
            raise ValueError('Peer in core kit site differs from deployment SSH destination')
        if self.run('uname','-m',capture=True).strip()!='aarch64':raise ValueError('Linux ARM64 required')
        self.run('test','-c','/dev/kvm')
        self.run('sudo','-n','true')
        self.overlay('preflight')
        return self.run('cat','/etc/machine-id',capture=True).strip()

    def cache(self):
        c=self.cfg
        args=['--role',self.role,'--cache',c['cache']]
        if c.get('source_dir'):args+=['--source-dir',c['source_dir']]
        elif c.get('mirror'):args+=['--source',c['mirror']]
        self.kit('prepare',*args)

    def packages(self):
        c=self.cfg
        for opts in ([],['--platform']):
            self.run('sudo','-n','python3',c['cache']+'/host_packages.py','--bundle',c['cache'],*opts,'install')

    def build(self):
        c=self.cfg
        exists=self.run('sh','-c','if test -e "$1"; then echo yes; fi','root',self.root,capture=True)
        if not exists.strip():
            self.kit('build','--cache',c['cache'],'--config',c['site'])
            return
        # An interrupted kit may have finished extraction before building the application.
        # Match its original release and site receipts before resuming that particular phase.
        proof=json.loads(self.run('cat',self.root+'/installation.json',capture=True))
        owner=json.loads(self.run('cat',self.root+'/.installer-owner.json',capture=True))
        digest=self.run('sha256sum',c['cache']+'/manifest.json',capture=True).split()[0]
        installed=json.loads(self.run('cat',self.root+'/site.json',capture=True))
        expected=json.loads(self.run('cat',c['site'],capture=True))
        if (proof.get('phase')!='INSTALLED_STOPPED' or proof.get('manifest_sha256')!=digest
                or owner.get('manifest_sha256')!=digest or installed!=expected):
            raise ValueError('Incomplete or foreign installation requires inspection: '+self.root)
        self.tool('services','bootstrap')


def deploy(cfg,plan=False):
    peer=cfg['peer_ssh']
    if not re.fullmatch(r'[\w.]+@[\w.-]+',peer):raise ValueError('Invalid peer SSH destination')
    ssh=['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=8',peer]
    nodes={r:Node(r,dict(cfg[r],expected_peer=peer),ssh) for r in ROLES}
    phases=['inspect both nodes','prepare core and peer','verify weights','start Beam ranks and Muse',
            'commission control services','provision Ubuntu guests','pair nodes','install guest workloads',
            'commission Windows guests','qualify and start workers','verify fresh publications']
    opts=validate(cfg)
    selection='all'
    workers=expected('linux',selection)
    if plan:return {'inference':PRESETS['linux'],'provider':opts.get('models',[]),'policy':opts.get('policy','release default'),'workloads':NOTICE,'workers':workers,'scope':'Linux dual-Station fleet','phases':phases,'peer':peer}
    core,peer_node=nodes['core'],nodes['peer']
    state=Path(cfg['journal']).expanduser()
    state.parent.mkdir(parents=True,exist_ok=True)
    signature=hashlib.sha256(json.dumps(cfg,sort_keys=True).encode()).hexdigest()
    with state.with_suffix('.lock').open('a+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        journal=json.loads(state.read_text()) if state.exists() else {'profile':signature,'done':[]}
        if journal['profile']!=signature:raise ValueError('Site changed since installation')
        def step(key,f):
            if key in journal['done']:return
            print('Applying '+key,flush=True)
            f()
            journal['done'].append(key)
            write_json(state,journal)
        identities=[nodes[r].inspect() for r in ROLES]
        if identities[0]==identities[1]:raise ValueError('Core and peer resolved to the same host')
        if journal.get('machines',identities)!=identities:raise ValueError('Host identity changed')
        journal['machines']=identities
        for r,n in nodes.items():
            if not journal.get('reserved'):
                n.run('test','!','-e',n.root)
                n.run('python3','-c',"import socket; s=socket.socket(); s.bind(('localhost',3110)); s.close()")
        journal['reserved']=True
        write_json(state,journal)
        for r,n in nodes.items():
            step('prepare-'+r,n.cache)
            step('host-packages-'+r,n.packages)
            step('build-'+r,n.build)
            step('runtime-'+r,lambda:n.overlay('install-current-runtime'))
            step('units-'+r,lambda:n.tool('services','install-units'))
            step('security-'+r,lambda:n.tool('security_install',privileged=True))
        root=Path(core.root)
        step('provider-enrollment',lambda:provider(cfg,'linux',root))
        step('controller-enrollment',lambda:controller(root,'linux',pwd.getpwuid(root.stat().st_uid).pw_name,cfg.get('controller_password','password')))
        fleet_root=Path(core.root)/'work/autonomous-fleet-20261027'
        step('workload-selection',lambda:workload_tools().install('linux',fleet_root,selection))
        for r,n in nodes.items():step('beam-weights-'+r,lambda:n.tool('models','verify','beam'))
        step('muse-weights',lambda:core.tool('models','verify','muse'))
        def beam():
            with concurrent.futures.ThreadPoolExecutor(2) as pool:
                list(pool.map(lambda n:n.tool('models','start','beam'),nodes.values()))
        step('beam-ranks',beam)
        step('muse',lambda:core.tool('models','start','muse'))
        step('verify-local-models',lambda:check_models('linux'))
        for r,n in nodes.items():
            step('control-'+r,lambda:n.tool('services','start-control'))
            step('ubuntu-'+r,lambda:n.tool('vm_setup','provision',privileged=True))
        pair=lambda:core.tool('pair','--peer-root',peer_node.root)
        step('pair',pair)
        for r,n in nodes.items():
            step('guest-software-'+r,lambda:n.tool('vm_setup','install-guests'))
            step('guest-upgrade-'+r,lambda:n.tool('workload_upgrade','--apply'))
            step('windows-guests-'+r,lambda:n.overlay('commission-windows-guests'))
        step('pair-desktops',pair)
        step('qualify',lambda:core.tool('qualify'))
        step('controller-login',lambda:health(cfg.get('controller_password','password')))
        step('route-canaries',lambda:commission(cfg,'linux',Path(core.root)))
        for r,n in nodes.items():step('commission-'+r,lambda:n.overlay('release-install-holds'))
        step('native',lambda:core.tool('services','start-fleet'))
        for r,n in nodes.items():step('start-guests-'+r,lambda:n.tool('vm_setup','start-guests'))
        step('robotics',lambda:peer_node.tool('services','start-robotics'))
        result=verify(cfg['url'],workers,cfg.get('verify_minutes',30))
        write_json(state.with_suffix('.publications.json'),result)
        return {'phase':'fresh publications verified','url':cfg['url'],'workers':len(result)}
