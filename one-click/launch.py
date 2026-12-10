"""Entry point shared by the Linux launcher and the Windows WSL commissioning path."""
import argparse
import json
import sys
from pathlib import Path

from rehearsal import install
from commission import local_model_url


def main():
    p = argparse.ArgumentParser()
    p.add_argument('platform',choices=['linux','windows'])
    p.add_argument('site',type=Path)
    p.add_argument('--plan',action='store_true')
    a = p.parse_args()
    cfg = json.loads(a.site.read_text(encoding='utf-8-sig'))
    if cfg.get('schema') != 1 or cfg.get('platform') != a.platform:
        p.error('Expected schema 1 and a matching platform')
    if cfg.get('mode') == 'rehearsal':
        for key in ['root','model','endpoint','opencode']:
            if not isinstance(cfg.get(key),str) or not cfg[key]:
                p.error('Missing rehearsal field: '+key)
        if a.plan:
            result = {'phase':'planned','platform':a.platform,'scope':'isolated native agent and project viewer','root':cfg['root'],'model':cfg['model'],'endpoint':local_model_url(cfg['endpoint'])}
        else:
            result = install(cfg,a.platform)
    elif cfg.get('mode') == 'fleet' and a.platform=='linux':
        from linux_install import deploy
        result = deploy(cfg,a.plan)
    else:
        p.error('Use mode rehearsal or launch the full fleet through its native platform installer')
    print(json.dumps(result,indent=2),flush=True)


if __name__ == '__main__':
    try:
        main()
    except (ValueError,OSError,RuntimeError) as exc:
        print('Deployment stopped:',exc,file=sys.stderr)
        sys.exit(1)
