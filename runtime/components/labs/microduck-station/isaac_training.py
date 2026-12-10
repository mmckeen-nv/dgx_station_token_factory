"""Guest-side client for the fixed, private Isaac Lab training interface."""
from pathlib import Path
import argparse,json,urllib.request,urllib.error
p=argparse.ArgumentParser();p.add_argument('action',choices=['status','start']);p.add_argument('--envs',type=int,default=64);p.add_argument('--iterations',type=int,default=5);p.add_argument('--seed',type=int,default=42);p.add_argument('--task',choices=['flat','rough'],default='flat');a=p.parse_args()
config=json.loads((Path.home()/'.hermes-vm/config.yaml').read_text());headers={'Authorization':'Bearer '+config['model']['api_key'],'Content-Type':'application/json'};data=None if a.action=='status' else json.dumps({'task':a.task,'envs':a.envs,'iterations':a.iterations,'seed':a.seed}).encode();req=urllib.request.Request('http://__DGX_LOOPBACK__:19004/'+a.action,data=data,headers=headers)
try:
 with urllib.request.urlopen(req,timeout=20) as r:result=json.load(r)
except urllib.error.HTTPError as e:result=json.load(e);result['http_status']=e.code
root=Path.home()/'workloads';(root/'isaac-training-status.json').write_text(json.dumps(result,indent=2));print(json.dumps(result,indent=2))
