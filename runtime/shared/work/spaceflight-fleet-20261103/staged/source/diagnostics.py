"""Derived mission diagnostics from saved trajectories; never changes solver verdicts."""
from pathlib import Path
import json,bisect,numpy as np
from scipy.optimize import minimize_scalar
from ephemeris import Ephemeris,GM,DAY
from mission_engine import TARGETS,RADIUS,atomic
R=Path(__file__).resolve().parent.parent

def evaluate(d,t):
 for seg in reversed(d['segments']):
  if seg[0][0]<=t<=seg[-1][0]:
   i=max(0,min(len(seg)-2,bisect.bisect_right([v[0] for v in seg],t)-1));a=np.array(seg[i]);b=np.array(seg[i+1]);h=b[0]-a[0];f=(t-a[0])/h
   p=(2*f**3-3*f*f+1)*a[1:4]+(f**3-2*f*f+f)*h*a[4:7]+(-2*f**3+3*f*f)*b[1:4]+(f**3-f*f)*h*b[4:7]
   v=(6*f*f-6*f)/h*a[1:4]+(3*f*f-4*f+1)*a[4:7]+(-6*f*f+6*f)/h*b[1:4]+(3*f*f-2*f)*b[4:7]
   return np.r_[p,v]
 raise ValueError('Outside saved coverage')
def main():
 E=Ephemeris();summaries=[]
 for path in sorted((R/'runs').glob('*/result.json')):
  d=json.loads(path.read_text());target=TARGETS.get(d['target']);tof=d['plan']['target_time_s'];end=d['coverage'][1]
  def energy(t,body):
   z=evaluate(d,t)-E.state(body,t);return float(z[3:]@z[3:]/2-GM[body]/np.linalg.norm(z[:3]))
  info={'final_solar_specific_energy_km2_s2':energy(end,10),'final_sun_distance_km':float(np.linalg.norm(evaluate(d,end)[:3]-E.pos(10,end))),'solar_escape_at_end':energy(end,10)>0}
  if tof:
   bounds=(max(0,tof-6*DAY),min(end,tof+6*DAY));opt=minimize_scalar(lambda t:np.linalg.norm(evaluate(d,t)[:3]-E.pos(target,t)),bounds=bounds,method='bounded',options={'xatol':.001});before=max(0,opt.x-30*DAY);after=min(end,opt.x+30*DAY)
   info.update(encounter_time_s=float(opt.x),encounter_altitude_km=float(opt.fun-RADIUS[target]),solar_energy_before_km2_s2=energy(before,10),solar_energy_after_km2_s2=energy(after,10),solar_energy_gain_km2_s2=energy(after,10)-energy(before,10),final_target_specific_energy_km2_s2=energy(end,target))
  d['diagnostics']=info;atomic(path,d);atomic(path.parent/'diagnostics.json',info)
  summaries.append({'id':d['id'],'status':d['status'],'numerical_passed':d['numerical_passed'],'mission_requirements_passed':d['mission_requirements_passed'],'maximum_repeat_discrepancy_km':max(x['convergence_km'] for x in d['validation']),**info})
 atomic(R/'MISSION-SUMMARY.json',dict(missions=summaries,trajectories=len(summaries),numerical_passes=sum(s['numerical_passed'] for s in summaries),mission_passes=sum(s['mission_requirements_passed'] for s in summaries)))
 print('Computed diagnostics for',len(summaries),'missions')
if __name__=='__main__':main()
