"""Write the worker's chosen policy as a validated JSON proposal."""
import argparse
import json
from pathlib import Path
from placement_study import spec
from plan_network import write_atomic

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('file',type=Path)
    p.add_argument('--hypothesis',required=True)
    p.add_argument('--counts',type=int,nargs='+',required=True)
    p.add_argument('--sweeps',type=int,required=True)
    p.add_argument('--order-seed',type=int,required=True)
    p.add_argument('--minimum-gain-pp-per-tower',type=float,required=True)
    p.add_argument('--move',nargs=3,type=int,metavar=('COUNT','RADIO','SITE'),action='append')
    p.add_argument('--site-pool',nargs='+',type=int)
    args=p.parse_args();cfg={k:v for k,v in vars(args).items() if k not in ('file','move') and v is not None}
    if args.move:
        cfg['first_moves']=[dict(zip(('count','tower','site'),m)) for m in args.move]
    try:spec(cfg,72)
    except ValueError as exc:p.error(str(exc))
    args.file.parent.mkdir(parents=True,exist_ok=True)
    write_atomic(args.file,(json.dumps(cfg,indent=2)+'\n').encode())
    print(args.file)
