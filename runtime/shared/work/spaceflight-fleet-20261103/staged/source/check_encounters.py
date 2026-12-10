import json,numpy as np
from build_system import R,ephem,GM
p=R/'SYSTEM-VALIDATION.json';report=json.loads(p.read_text());d=json.loads((R/'data/system.json').read_text());checks=[]
for m in d['missions']:
 a=np.array(m['segments'][1]);j=ephem(599,a[:,0]).T;rel=a[:,1:]-j;r=np.linalg.norm(rel[:,:3],axis=1);en=np.sum(rel[:,3:]**2,axis=1)/2-GM[599]/r
 check=dict(id=m['id'],minimum_sampled_Jupiter_altitude_km=float(min(r)-71492),maximum_sampled_Jupiter_radius_km=float(max(r)),minimum_planet_relative_energy_km2_s2=float(min(en)),maximum_planet_relative_energy_km2_s2=float(max(en)))
 assert min(r)>71492
 if m['burn_delta_v_km_s']:
  assert max(en)<0;check['capture_remains_bound_over_45_days']=True
 else:
  energies=[]
  for row in [m['segments'][0][0],m['segments'][1][-1]]:
   z=np.array(row[1:])-ephem(10,row[0]);energies.append(float(np.dot(z[3:],z[3:])/2-GM[10]/np.linalg.norm(z[:3])))
  check['solar_specific_energy_start_end_km2_s2']=energies
  if m['id']=='jupiter-explorer':assert energies[-1]>0 and energies[-1]>energies[0]
 checks.append(check)
report['encounter_physics_checks']=checks;p.write_text(json.dumps(report,indent=2));print(json.dumps(checks,indent=2))
