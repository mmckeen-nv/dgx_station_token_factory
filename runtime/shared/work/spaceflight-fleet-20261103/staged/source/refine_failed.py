import json,concurrent.futures
from mission_engine import R,init,process
if __name__=='__main__':
 fleet=json.loads((R/'data/fleet-specifications.json').read_text());jobs=[]
 for c in fleet:
  result=R/'runs'/c['id']/'result.json'
  if result.exists() and not json.loads(result.read_text())['numerical_passed'] and c['id']!='faraday':c['_refine_steps']=True;jobs.append(c)
 with concurrent.futures.ProcessPoolExecutor(max_workers=3,initializer=init) as pool:
  futures=[pool.submit(process,c) for c in jobs]
  for f in concurrent.futures.as_completed(futures):print(json.dumps(f.result()),flush=True)
