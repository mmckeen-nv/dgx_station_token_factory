"""Create a per-user Linux site profile without placing site data in the checkout."""
import json
import os
from pathlib import Path
import tempfile
from fleet_options import ask_linux


def settings_path():
    return Path(os.environ.get('XDG_CONFIG_HOME',Path.home()/'.config'))/'dgx-token-factory/site.linux.json'


def configure(directory, target):
    mode=input('Deployment mode [fleet] (Enter for a clean installation, or type rehearsal): ').strip() or 'fleet'
    if mode not in ('rehearsal','fleet'):
        raise ValueError('Expected rehearsal or fleet')
    template=mode
    if mode=='fleet' and input('Use the shared install-media folder? [Y/n] ').lower() not in ('n','no'):
        template='clean'
    data=json.loads((directory/'profiles'/f'{template}.linux.json').read_text())
    def collect(obj, prefix=''):
        for key, default in obj.items():
            if isinstance(default,dict):
                collect(default,prefix+key+'.')
            elif key=='fabric_gid':
                value=input(f'{prefix}{key} [{default}]: ').strip()
                obj[key]=int(value) if value else default
                if not 0<=obj[key]<=255:raise ValueError('Invalid fabric GID index')
            elif isinstance(default,str) and key not in ('platform','mode'):
                label=prefix+key
                if default and default!='0'*64:
                    label+=' ['+default+']'
                val=input(label+': ').strip()
                if not val and (not default or default=='0'*64):
                    raise ValueError('Value required for '+prefix+key)
                obj[key]=val or default
    choices = ask_linux() if mode == "fleet" else {}
    collect(data)
    if mode=='fleet':
        opts=choices['inference']
        if opts.get('api_key') and not opts.get('base_url'):
            origin=input('Inference Hub HTTPS origin without /v1: ').strip().rstrip('/')
            if not origin.startswith('https://') or '/' in origin[8:] or '@' in origin:
                raise ValueError('Expected HTTPS origin')
            for node in ('core','peer'): data[node]['cloud_origin']=origin
        ca=input('Operator CA PEM on the core (Enter for system trust): ').strip()
        if ca:data['operator_ca']=ca
    data.update(choices)
    target.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile('w',dir=target.parent,delete=False) as handle:
        path=Path(handle.name)
        try:
            json.dump(data,handle,indent=2)
            handle.write('\n')
            handle.flush()
            os.link(path,target)
        finally:
            path.unlink(missing_ok=True)
    print('Saved site profile to',target)
