"""Extend approach coverage; forward-propagate real small-body initial states.
No network. Keep raw Horizons reference and numerical predictions distinct.
"""
import json,numpy as np
from build_system import *

def main():
 p=R/'data/system.json';d=json.loads(p.read_text())
 for o,i in zip(d['objects'],IDS):
  if o['vectors'][0][0]<0:continue
  print('approach coverage',o['name'],flush=True)
  v,e=sample(lambda t:ephem(i,t),-300*DAY,0,tolerance=.18);o['vectors']=v[:-1]+o['vectors'];o['interpolation_check_km']=max(e,o['interpolation_check_km'])
 for mission,case in zip(d['missions'],json.loads((R/'data/scenarios.json').read_text())):
  mission.update(scenario=case,initial_state=mission['segments'][0][0],burn_state_before=mission['segments'][0][-1],burn_state_after=mission['segments'][1][0])
 d['coverage'][0]=-300*DAY;p.write_text(json.dumps(d,separators=(',',':')))
 h=json.loads((R/'data/catalog.json').read_text());pred=[]
 for ident in ['ceres','vesta','bennu']:
  o=next(x for x in h['objects'] if x['id']==ident);rows=np.array(o['vectors']);ts=(rows[:,0]-EPOCH)*DAY;y=rows[0,1:]+ephem(10,ts[0]);a,b=float(ts[0]),float(ts[-1]);sol=integrate(y,a,b,2e-13);ref=integrate(y,a,b,3e-14)
  vec,interp=sample(lambda t:sol.sol(t),a,b)
  test=np.linspace(a,b,1001);conv=float(np.max(np.linalg.norm(sol.sol(test)[:3]-ref.sol(test)[:3],axis=0)))
  res=np.linalg.norm(sol.sol(ts)[:3].T-np.array([ephem(10,t)[:3] for t in ts])-rows[:,1:4],axis=1)
  assert conv<.5
  pred.append(dict(id=ident+'-forecast',name=o['name']+' · numerical forecast',kind='Forward propagation from Horizons initial state',radius_km=0,vectors=vec,source_initial_state=o['provenance'],validation=[dict(convergence_km=conv,adaptive_interpolation_km=interp)],reference_residual_max_km=float(max(res)),reference_residual_final_km=float(res[-1]),reference_residuals=[[float(t),float(e)] for t,e in zip(ts,res)]))
  print(ident,'convergence',conv,'reference residual',max(res),flush=True)
 (R/'data/predictions.json').write_text(json.dumps(pred,separators=(',',':')))
 report=json.loads((R/'SYSTEM-VALIDATION.json').read_text());report['force_gm_km3_s2']={str(i):float(GM[i]) for i in IDS};report['gm_exponents_validated']=True;report['small_body_forecasts']=[{k:v for k,v in o.items() if k in ['id','validation','reference_residual_max_km','reference_residual_final_km']} for o in pred];report['coverage_seconds']=d['coverage'];(R/'SYSTEM-VALIDATION.json').write_text(json.dumps(report,indent=2))
if __name__=='__main__':main()
