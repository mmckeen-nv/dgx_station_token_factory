"""Create a per-user Linux site profile without placing site data in the checkout."""
import json
import os
from pathlib import Path
import tempfile
from fleet_options import ask_linux


def settings_path():
    return Path(os.environ.get('XDG_CONFIG_HOME',Path.home()/'.config'))/'dgx-token-factory/site.linux.json'


def configure(directory, target):
    mode=input('Deployment mode [fleet] (Enter to clone the demo, or type rehearsal): ').strip() or 'fleet'
    if mode not in ('rehearsal','fleet'):
        raise ValueError('Expected rehearsal or fleet')
    data=json.loads((directory/'profiles'/f'{mode}.linux.json').read_text())
    def collect(obj, prefix=''):
        for key, default in obj.items():
            if isinstance(default,dict):
                collect(default,prefix+key+'.')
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
