"""Enroll a freshly installed platform; run before starting its worker services."""
import argparse
import importlib
import json
import os
from pathlib import Path
import pwd
import secrets
import shutil
import subprocess
import tarfile
import tempfile
import urllib.error
import urllib.request
import time

from fleet_options import validate

HERE = Path(__file__).resolve().parent
RUNTIME = next(p for p in (HERE/'runtime', HERE.parent/'runtime') if (p/'materialize.py').is_file())


def save(path, data, mode=0o600):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(data.encode()); f.flush()
            temp.chmod(mode)
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def setup_auth(app, password):
    marker = app/'.fleet-auth-enrolled'
    if marker.is_file():
        return
    env = app/'.env.local'
    lines = env.read_text().splitlines() if env.exists() else []
    auth = {'OPENSHELL_CONTROL_PASSWORD':password, 'OPENSHELL_CONTROL_AUTH_SECRET':secrets.token_urlsafe(48),
            'OPENSHELL_CONTROL_RECOVERY_TOKEN':secrets.token_urlsafe(32),'OPENSHELL_CONTROL_AUTH_DISABLED':'false'}
    lines = [line for line in lines if line.strip().split('=',1)[0] not in auth]
    save(env,'\n'.join(lines+[key+'='+json.dumps(value,ensure_ascii=False) for key,value in auth.items()])+'\n')
    save(marker,'Operator owns future password changes through /setup-account.\n')


def controller(root, platform, user, password):
    app = root/'openshell_controller'
    owner = pwd.getpwnam(user)
    if owner.pw_uid == 0:
        raise ValueError('Set an unprivileged WSL controller account')
    app.mkdir(exist_ok=True, parents=True)
    if not (app/'server.mjs').is_file():
        with tarfile.open(RUNTIME/'components/controller/openshell-controller.tar.gz') as tar:
            for f in tar.getmembers():
                if not f.isfile() or Path(f.name).is_absolute() or '..' in Path(f.name).parts:
                    raise ValueError('Unexpected controller source member')
            tar.extractall(app)
    if not (app/'app/api/auth/setup/route.ts').is_file():
        raise ValueError('Controller media lacks the account setup and rotation route')
    setup_auth(app, password)
    node = shutil.which('node')
    if platform == 'linux' and (root/'runtime/node-web/bin/node').is_file():
        node = str(root/'runtime/node-web/bin/node')
    if not node:
        raise ValueError('Install Node and npm in the platform image')
    env = dict(os.environ, HOME=owner.pw_dir, PATH=str(Path(node).parent)+':'+os.environ['PATH'],
               NEXT_TELEMETRY_DISABLED='1')
    run_as = []
    if os.geteuid()==0:
        shutil.chown(app,user=user)
        for file in app.rglob('*'):
            if not file.is_symlink(): os.chown(file,owner.pw_uid,owner.pw_gid)
        run_as=['runuser','-u',user,'--']
    if not (app/'.next/BUILD_ID').is_file():
        for command in (['npm','ci','--no-audit','--no-fund'],['npm','run','build']):
            subprocess.run(run_as+command,env=env,cwd=app,check=True)
    if platform=='windows':
        unit=Path('/etc/systemd/system/tokenfactory-openshell-controller.service')
        text=f"""[Unit]
Description=Token Factory OpenShell Controller
After=network.target
[Service]
User={user}
WorkingDirectory={app}
Environment=NODE_ENV=production HOSTNAME=localhost PORT=3000
ExecStart={node} server.mjs
Restart=on-failure
UMask=0077
[Install]
WantedBy=multi-user.target
"""
        if unit.exists() and unit.read_text()!=text:raise ValueError('Controller service already owned by another installation')
        save(unit,text,0o644)
        subprocess.run(['systemctl','daemon-reload'],check=True)
        subprocess.run(['systemctl','enable','--now',unit.name],check=True)


def health(password):
    endpoint='http://localhost:3000'
    request=urllib.request.Request(endpoint+'/api/auth/login',json.dumps({'password':password}).encode(),
                                   headers={'Content-Type':'application/json','Origin':endpoint})
    for _ in range(45):
        try:
            with urllib.request.urlopen(request,timeout=5) as r:
                if not r.headers.get('Set-Cookie') or not json.load(r).get('ok'):raise ValueError('Controller login did not issue a session')
            return
        except urllib.error.HTTPError:
            raise ValueError('Controller rejected the configured login') from None
        except OSError:time.sleep(1)
    raise RuntimeError('OpenShell Controller did not answer on its configured loopback port')


def model_mode(root):
    # Use the same flag as the release Qwen unit and the dashboard registry.
    import sys
    sys.path.insert(0,str(root))
    from model_registry import GLM_DEDICATED
    GLM_DEDICATED.parent.mkdir(parents=True,exist_ok=True)
    GLM_DEDICATED.touch(exist_ok=True)


def check_models(platform):
    targets = ([(8005,'reflection/Beam-1.0-501B-A23B-NVFP4'),(8007,'muse-glimmer-nvfp4')]
               if platform=='linux' else [(18110,'glm-5.3-flash-nvfp4')])
    for port, model in targets:
        deadline=time.monotonic()+1800
        while True:
            try:
                with urllib.request.urlopen(f'http://localhost:{port}/v1/models',timeout=5) as r:
                    if not any(m.get('id')==model for m in json.load(r)['data']):
                        raise ValueError('Waiting for '+model)
                with urllib.request.urlopen(f'http://localhost:{port}/health',timeout=5) as health_response:
                    if health_response.status!=200:raise ValueError('Model still starting')
                if platform=='windows':
                    probe=urllib.request.Request(f'http://localhost:{port}/tokenize',
                        data=json.dumps({'model':model,'prompt':'ready'}).encode(),
                        headers={'Content-Type':'application/json'})
                    with urllib.request.urlopen(probe,timeout=10) as response:
                        if not json.load(response).get('count'):raise ValueError('Tokenization unavailable')
                print('Ready:',model,flush=True)
                break
            except (OSError,ValueError,KeyError): pass
            if time.monotonic()>=deadline:raise ValueError('Model readiness timed out for '+model+' on port '+str(port))
            time.sleep(3)


def module_path(platform, root):
    return root/('external_routing.py' if platform=='windows' else 'work/flint-beam-routing-20261027/private_routes.py')


def provider(cfg, platform, root):
    opts=validate(cfg)
    script=module_path(platform,root)
    if 'site-provider.json' not in script.read_text():
        raise ValueError('Rebuild platform media with the current rendered routing source before enrollment')
    if platform=='linux':
        policy=script.with_name('routing-config.json')
        existing=json.loads(policy.read_text()) if policy.exists() else {}
        existing.update(json.loads((RUNTIME/'components/routing/linux-default.json').read_text()))
        save(policy,json.dumps(existing))
    fields = ('preset', 'base_url', 'models', 'policy', 'balance', 'concurrency', 'context_tokens', 'output_tokens')
    public = {name: opts[name] for name in fields if name in opts}
    key=opts.get('api_key','')
    public['has_key']=bool(key)
    save(script.with_name('site-provider.json'),json.dumps(public),0o644)
    credential = script.with_name('site-provider.credential')
    if key:
        save(credential, key if platform=='linux' else 'Native Switchyard owns this credential.\n')
    else:
        credential.unlink(missing_ok=True)
    return script


def commission(cfg, platform, root):
    import sys
    opts=validate(cfg)
    script=module_path(platform,root)
    sys.path.insert(0,str(script.parent))
    mod=importlib.import_module(script.stem)
    if opts.get('api_key'):
        for key in mod.MODELS:
            if not mod.canary(key)['ok']:
                if opts['preset']=='custom':
                    raise ValueError('Hosted tool/stream canary failed for '+mod.MODELS[key]['id'])
                print('Hosted model unavailable:',mod.MODELS[key]['id'],flush=True)
    state=mod.load()
    state['enabled']=opts['preset']=='custom'
    if opts['preset']=='custom':
        state['overflow_enabled']=opts['policy'] in ('overflow','provider-first')
    if opts['preset']=='custom':
        state['max_concurrency']=opts['concurrency']
        state['models']={key:{'enabled':True} for key in mod.MODELS}
        if platform=='linux':
            local=script.with_name('routing-config.json')
            value=json.loads(local.read_text());value['enabled']=True;mod.atomic(local,value)
    mod.atomic(mod.ROOT/'config.json',state)


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('platform',choices=['windows','linux'])
    cli.add_argument('phase',choices=['validate','install','commission','health','transport','model-mode','models'])
    cli.add_argument('profile',type=Path)
    cli.add_argument('root',type=Path)
    cli.add_argument('--user')
    args=cli.parse_args()
    cfg=json.loads(args.profile.read_text(encoding='utf-8-sig')); opts=validate(cfg)
    if args.phase=='install':
        provider(cfg,args.platform,args.root)
        controller(args.root,args.platform,args.user or pwd.getpwuid(os.getuid()).pw_name,cfg.get('controller_password','password'))
    elif args.phase=='commission':commission(cfg,args.platform,args.root)
    elif args.phase=='model-mode':model_mode(args.root)
    elif args.phase=='models':check_models(args.platform)
    elif args.phase=='health':health(cfg.get('controller_password','password'))
    elif args.phase=='transport':
        import sys
        script=module_path(args.platform,args.root);sys.path.insert(0,str(script.parent))
        mod=importlib.import_module(script.stem)
        print(json.dumps({'base_url':mod.URL.rsplit('/',2)[0],
                          'routes':{key:row['id'] for key,row in mod.MODELS.items()}}))
