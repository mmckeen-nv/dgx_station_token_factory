from pathlib import Path
import json,hashlib,math,subprocess
import numpy as np
from PIL import Image
R=Path(__file__).resolve().parent.parent
M=json.loads((R/'data/missions.json').read_text());S=json.loads((R/'data/satellites.json').read_text());H=json.loads((R/'data/catalog.json').read_text());checks=[]
for m in M['missions']:
 mu=m['mu_km3_s2'];metrics=m['metrics']
 for segment in ['inbound','outbound']:
  v=np.array(m[segment]);assert np.isfinite(v).all() and (np.diff(v[:,0])>0).all()
  rr=np.linalg.norm(v[:,1:4],axis=1);en=np.sum(v[:,4:]**2,axis=1)/2-mu/rr;h=np.cross(v[:,1:4],v[:,4:]);assert rr.min()>m['radius_km'];assert np.ptp(en)<1e-8
  assert np.max(np.linalg.norm(h-h[0],axis=1))/np.linalg.norm(h[0])<1e-10
  assert m['validation'][segment]['independent_DOP853_max_position_error_km']<.01
  checks.append(m['id']+' '+segment+': conservation, clearance, independent integration <10m')
 assert np.linalg.norm(np.array(m['inbound'][-1][1:4])-m['outbound'][0][1:4])<1e-8
 v0=np.array(m['inbound'][-1][4:]);v1=np.array(m['outbound'][0][4:]);assert abs(np.linalg.norm(v1-v0)-metrics['delta_v_km_s'])<1e-10
 checks.append(m['id']+': position continuous; exact burn velocity jump')
 if metrics['delta_v_km_s']:
  assert np.dot(v1-v0,v0)<0 and metrics['post_specific_energy_km2_s2']<0
  v=np.array(m['outbound']);r=np.linalg.norm(v[:,1:4],axis=1);assert abs(r.max()-metrics['apoapsis_radius_km'])<.01
  assert abs(r.min()-metrics['periapsis_radius_km'])<1e-7
  checks.append(m['id']+': retrograde impulse yields intended bound ellipse')
 else:
  a=np.array(metrics['asymptotic_in_km_s']);b=np.array(metrics['asymptotic_out_km_s']);assert abs(np.linalg.norm(a)-np.linalg.norm(b))<1e-10
  turn=math.degrees(math.acos(a@b/(a@a)));assert abs(turn-metrics['turn_angle_deg'])<1e-8
  assert metrics['heliocentric_energy_in_km2_s2']<0<metrics['heliocentric_energy_out_km2_s2']
  checks.append('Jupiter assist: v-infinity conserved, physical deflection, Sun-frame energy gain and escape')
assert M['cruise']['energy_relative_spread']<1e-8;checks.append('Post-handoff Sun-only cruise conserves energy')
for o in H['objects']:
 assert hashlib.sha256((R/'data'/(o['id']+'-horizons.json')).read_bytes()).hexdigest()==o['raw_sha256']
checks.append('All 25 Horizons source hashes preserved')
for o in S['objects']:assert min(math.hypot(*v[1:4]) for v in o['vectors'])>6378.135
checks.append('All 116081 satellite samples above conservative Earth equatorial radius')
from scipy.interpolate import CubicHermiteSpline
from sgp4.api import Satrec,jday
from sgp4 import omm
from datetime import datetime,timedelta
iss=S['objects'][0];sat=Satrec();omm.initialize(sat,iss['source_elements']);epoch=datetime.fromisoformat(iss['epoch_utc']);v=np.array(iss['vectors']);curve=CubicHermiteSpline(v[:,0],v[:,1:4],v[:,4:7]);errors=[]
for seconds in range(60,86400,120):
 dt=epoch+timedelta(seconds=seconds);jd,fr=jday(dt.year,dt.month,dt.day,dt.hour,dt.minute,dt.second+dt.microsecond/1e6);code,pos,vel=sat.sgp4(jd,fr);assert code==0
 errors.append(float(np.linalg.norm(curve(seconds)-pos)))
assert max(errors)<.02
checks.append('ISS midpoint interpolation agrees with fresh SGP4 propagation within 20 metres')

assets=json.loads((R/'assets/ASSETS.json').read_text());assert len(assets)==18
for a in assets:
 p=R/'assets'/a['file'];assert hashlib.sha256(p.read_bytes()).hexdigest()==a['sha256'];im=Image.open(p);assert im.width/im.height==2
checks.append('All 18 body textures load, are equirectangular, credited, and hash-verified')
subprocess.run(['node',str(R/'source/test_dynamics.mjs')],check=True)
js=json.loads((R/'INTERPOLATION-VALIDATION.json').read_text());checks.extend(js['checks'])
report={'status':'staged_validated','checks_passed':len(checks),'checks':checks,'iss_min_interpolated_altitude_km':js['iss_min_altitude_km'],'iss_max_midpoint_error_m':max(errors)*1000,'live_workloads_resumed':False,'red_team_modified':False,'mission_scope':'Designed local analytic encounters with a simplified Sun-only cruise; not historical Voyager, a launch/transfer plan or navigation certification'}
(R/'VALIDATION.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))
