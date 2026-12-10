"""Reproducible, offline analytic conics. Numerical cross-check uses DOP853.
Units km, s. Local designed encounters, NOT a reconstructed Voyager mission.
No launch/transfer optimizer, finite burns, J2, radiation or moon targeting.
"""
from pathlib import Path
import json, math
import numpy as np
from scipy.integrate import solve_ivp
R=Path(__file__).resolve().parent.parent
H=json.loads((R/'data/catalog.json').read_text())
MU_SUN=132712440041.279419
MU={'jupiter':126686531.9,'mars':42828.375662}
RAD={'jupiter':71492.,'mars':3396.19} # conservative equatorial surface clearance

def hyperbola(mu,rp,vi,t,P,Q):
 a=mu/vi**2;e=1+rp/a;n=math.sqrt(mu/a**3);M=t*n
 x=math.asinh(M/e)
 for _ in range(40):
  dx=(e*math.sinh(x)-x-M)/(e*math.cosh(x)-1);x-=dx
  if abs(dx)<1e-13:break
 r=a*(e*math.cosh(x)-1);p=a*(e**2-1)
 xx=a*(e-math.cosh(x));yy=a*math.sqrt(e*e-1)*math.sinh(x)
 vx=-a*math.sinh(x)*math.sqrt(mu/a**3)/(e*math.cosh(x)-1)
 vy=a*math.sqrt(e*e-1)*math.cosh(x)*math.sqrt(mu/a**3)/(e*math.cosh(x)-1)
 return np.r_[xx*P+yy*Q,vx*P+vy*Q]

def ellipse(mu,rp,ra,t,P,Q):
 a=(rp+ra)/2;e=(ra-rp)/(ra+rp);M=math.sqrt(mu/a**3)*t;x=M
 for _ in range(40):
  dx=(x-e*math.sin(x)-M)/(1-e*math.cos(x));x-=dx
  if abs(dx)<1e-13:break
 d=math.sqrt(mu/a**3)/(1-e*math.cos(x))
 return np.r_[a*(math.cos(x)-e)*P+a*math.sqrt(1-e*e)*math.sin(x)*Q,-a*math.sin(x)*d*P+a*math.sqrt(1-e*e)*math.cos(x)*d*Q]

def energy(v,mu): return float(np.dot(v[3:],v[3:])/2-mu/np.linalg.norm(v[:3]))
def fun(mu):
 def f(t,y):return np.r_[y[3:],-mu*y[:3]/np.linalg.norm(y[:3])**3]
 return f

def check_segment(vectors,mu):
 a=np.array(vectors);ts=a[:,0];v=a[:,1:];es=np.array([energy(s,mu) for s in v]);hs=np.cross(v[:,:3],v[:,3:]);err=float(np.ptp(es)/max(abs(es[0]),1))
 sol=solve_ivp(fun(mu),(float(ts[0]),float(ts[-1])),v[0],method='DOP853',rtol=2e-12,atol=1e-10,t_eval=ts)
 assert sol.success
 d=np.max(np.linalg.norm(sol.y.T[:,:3]-v[:,:3],axis=1));h=float(np.max(np.linalg.norm(hs-hs[0],axis=1))/np.linalg.norm(hs[0]))
 assert err<1e-10 and h<1e-10 and d<.01,(err,h,d)
 return dict(energy_relative_spread=err,angular_momentum_relative_drift=h,independent_DOP853_max_position_error_km=float(d),minimum_radius_km=float(np.min(np.linalg.norm(v[:,:3],axis=1))))

def rows(fn,t):return [[float(x),*map(float,fn(float(x)))] for x in t]

def create(kind,planet,rp,vi,ra=None):
 mu=MU[planet];j=next(o for o in H['objects'] if o['id']==planet)
 eph=np.array(j['vectors'][0]);V=eph[4:];P=-V/np.linalg.norm(V)
 q=eph[1:4]-np.dot(eph[1:4],P)*P;Q=q/np.linalg.norm(q)
 if planet=='mars':P=np.array([1.,0,0]);Q=np.array([0.,1.,0])
 e=1+rp*vi**2/mu;delta=2*math.asin(1/e)
 before=vi/e*P+vi*math.sqrt(e*e-1)/e*Q;after=-vi/e*P+vi*math.sqrt(e*e-1)/e*Q
 vp=math.sqrt(vi*vi+2*mu/rp)
 t0=-36000 if planet=='jupiter' else -7200
 inbound=rows(lambda t:hyperbola(mu,rp,vi,t,P,Q),np.linspace(t0,0,1001))
 if ra:
  a=(rp+ra)/2;period=2*math.pi*math.sqrt(a**3/mu);vafter=math.sqrt(mu*(2/rp-1/a));dv=vp-vafter
  outbound=rows(lambda t:ellipse(mu,rp,ra,t,P,Q),np.linspace(0,period*1.25,2501));status='Bound orbit after impulsive retrograde insertion';t1=period*1.25
 else:
  dv=0;period=None;t1=-t0;outbound=rows(lambda t:hyperbola(mu,rp,vi,t,P,Q),np.linspace(0,t1,1001));status='Unpowered Jupiter gravity assist'
 checks={'inbound':check_segment(inbound,mu),'outbound':check_segment(outbound,mu)}
 assert checks['inbound']['minimum_radius_km']>RAD[planet] and checks['outbound']['minimum_radius_km']>RAD[planet]
 assert np.linalg.norm(np.array(inbound[-1][1:4])-outbound[0][1:4])<1e-8
 metrics=dict(v_infinity_km_s=vi,periapsis_radius_km=rp,periapsis_altitude_km=rp-RAD[planet],incoming_eccentricity=e,turn_angle_deg=math.degrees(delta),periapsis_speed_before_km_s=vp,delta_v_km_s=dv,period_s=period,apoapsis_radius_km=ra,post_specific_energy_km2_s2=energy(np.array(outbound[0][1:]),mu))
 if not ra:
  vin=V+before;vout=V+after;ein=float(vin@vin/2-MU_SUN/np.linalg.norm(eph[1:4]));eout=float(vout@vout/2-MU_SUN/np.linalg.norm(eph[1:4]))
  metrics.update(heliocentric_speed_in_km_s=float(np.linalg.norm(vin)),heliocentric_speed_out_km_s=float(np.linalg.norm(vout)),heliocentric_energy_in_km2_s2=ein,heliocentric_energy_out_km2_s2=eout,solar_escape_v_infinity_km_s=math.sqrt(2*eout) if eout>0 else 0,planet_velocity_km_s=V.tolist(),asymptotic_in_km_s=before.tolist(),asymptotic_out_km_s=after.tolist())
  assert eout>0 and ein<0 and abs(np.linalg.norm(before)-np.linalg.norm(after))<1e-12
  actual=math.degrees(math.acos(float(np.dot(before,after)/vi**2)));assert abs(actual-metrics['turn_angle_deg'])<1e-10
 else:
  assert metrics['post_specific_energy_km2_s2']<0
  assert abs(np.linalg.norm(np.array(inbound[-1][4:])-outbound[0][4:])-dv)<1e-10
 return dict(id=kind,planet=planet,name={'jupiter-assist':'Jupiter slingshot','mars-capture':'Mars orbit insertion','jupiter-capture':'Jupiter orbit insertion'}[kind],classification='designed_mission_simulation',status=status,mu_km3_s2=mu,radius_km=RAD[planet],timescale='seconds from periapsis',frame='Planet-centered inertial; axes aligned to ICRF',epoch_jd_tdb=float(eph[0]),inbound=inbound,outbound=outbound,metrics=metrics,validation=checks,position_continuous=True,velocity_discontinuity_at_burn=bool(ra))

missions=[create('jupiter-assist','jupiter',5*RAD['jupiter'],12),create('mars-capture','mars',RAD['mars']+400,3,RAD['mars']+20000),create('jupiter-capture','jupiter',5*RAD['jupiter'],8,30*RAD['jupiter'])]
# Post-assist cruise: finite-radius handoff of the simulated planet-relative state,
# using an actual interpolated planet state. Integrate only Sun gravity thereafter.
j=next(o for o in H['objects'] if o['id']=='jupiter');from scipy.interpolate import CubicHermiteSpline
s=np.array(j['vectors']);te=(s[:,0]-s[0,0])*86400
jp=CubicHermiteSpline(te,s[:,1:4],s[:,4:7]);enc=missions[0]
# Continue the hyperbola to the conventional Laplace sphere-of-influence boundary.
# This avoids dropping strong Jupiter gravity immediately after the visible close pass.
rsoi=float(np.linalg.norm(s[0,1:4])*(MU['jupiter']/MU_SUN)**.4)
vi=enc['metrics']['v_infinity_km_s'];rp=enc['metrics']['periapsis_radius_km'];a=MU['jupiter']/vi**2;e=1+rp/a
hh=math.acosh((rsoi/a+1)/e);t=(e*math.sinh(hh)-hh)/math.sqrt(MU['jupiter']/a**3)
P=-s[0,4:]/np.linalg.norm(s[0,4:]);Q=s[0,1:4]-np.dot(s[0,1:4],P)*P;Q/=np.linalg.norm(Q)
local=hyperbola(MU['jupiter'],rp,vi,t,P,Q)
assert abs(np.linalg.norm(local[:3])-rsoi)<1e-5 and t<te[-1]
y0=np.r_[jp(t)+local[:3],jp(t,1)+local[3:]]
ts=np.linspace(0,4*365.25*86400,1801);sol=solve_ivp(fun(MU_SUN),(0,float(ts[-1])),y0,method='DOP853',rtol=2e-12,atol=1e-8,t_eval=ts);assert sol.success
es=np.array([energy(v,MU_SUN) for v in sol.y.T]);assert np.ptp(es)/abs(es[0])<1e-8 and es[0]>0
cruise=dict(handoff_radius_km=rsoi,handoff_seconds_after_periapsis=t,handoff_planet_relative_state=local.tolist(),handoff_heliocentric_state=y0.tolist(),name='Post-Jupiter escape cruise',frame='Sun-centered ICRF',timescale='seconds from finite-radius handoff',epoch_jd_tdb=enc['epoch_jd_tdb']+t/86400,vectors=[[float(t),*map(float,v)] for t,v in zip(ts,sol.y.T)],specific_energy_km2_s2=float(es[0]),energy_relative_spread=float(np.ptp(es)/abs(es[0])),note='Illustrative patched-conic continuation. Jupiter force is dropped at the Laplace sphere-of-influence handoff; remaining Jupiter deflection and other planets are omitted. Not a high-fidelity interplanetary mission solution.')
report=dict(schema_version=1,status='staged_only',solver='Analytic Kepler hyperbola/ellipse; independent scipy DOP853 check',limits='Point-mass two-body encounters, instantaneous insertion impulses, no J2, Sun tides, atmosphere, moons, navigation or propulsion limits. Designed scenarios, not historical Voyager and not Earth-departure solutions.',constants_source='https://ssd.jpl.nasa.gov/astro_par.html ; JPL Horizons target headers',missions=missions,cruise=cruise)
(R/'data/missions.json').write_text(json.dumps(report,separators=(',',':'),allow_nan=False))
print(json.dumps([{k:v for k,v in x.items() if k in ['name','metrics','validation']} for x in missions],indent=2))
