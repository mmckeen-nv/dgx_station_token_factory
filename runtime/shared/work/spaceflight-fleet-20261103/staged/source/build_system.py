"""Offline restricted N-body mission laboratory. km, seconds, ICRF/SSB, TDB.
Planet states are prescribed by JPL SPK, not dynamically integrated test particles.
Convergence measures numerical repeatability, NOT navigation/prediction accuracy.
"""
from pathlib import Path
import json,re, argparse
import numpy as np
from scipy.integrate import solve_ivp
from jplephem.spk import SPK
R=Path(__file__).resolve().parent.parent
DAY=86400.; EPOCH=2461347.5; AU=149597870.7
K=SPK.open(str(R/'kernels/de440s-2026-2042.bsp')); J=SPK.open(str(R/'kernels/jup365-2026-2042.bsp'))
GM={int(i):float(v.replace('D','E')) for i,v in re.findall(r'BODY(\d+)_GM\s*=\s*\(\s*([\d.ED+\-]+)',(R/'kernels/gm_de440.tpc').read_text())}
assert 398000 < GM[399] < 399000 and 4900 < GM[301] < 4910 and 6.8e6 < GM[8] < 6.9e6 and 970 < GM[9] < 980, 'SPICE GM exponent parsing failed'
IDS=[10,1,2,399,301,4,599,501,502,503,504,6,7,8,9]
NAMES=['Sun','Mercury','Venus','Earth','Moon','Mars system','Jupiter','Io','Europa','Ganymede','Callisto','Saturn system','Uranus system','Neptune system','Pluto system']
KEYS=['sun','mercury','venus','earth','moon','mars','jupiter','io','europa','ganymede','callisto','saturn','uranus','neptune','pluto']
RAD=[695700,2439.7,6051.8,6378.137,1737.4,3396.19,71492,1821.6,1560.8,2634.1,2410.3,60268,25559,24764,1188.3]
MUS=np.array([GM[i] for i in IDS]); RS=np.array(RAD)
def raw(k,c,b,jd):
 p,v=k[c,b].compute_and_differentiate(EPOCH,jd);return np.r_[p,v/DAY]
def ephem(i,t):
 jd=np.asarray(t)/DAY
 if i in [399,301]:return raw(K,0,3,jd)+raw(K,3,i,jd)
 if i>=500:return raw(K,0,5,jd)+raw(J,5,i,jd)
 return raw(K,0,i,jd)
def force(t,y):
 pos=np.array([ephem(i,t)[:3] for i in IDS]);d=pos-y[:3];r=np.linalg.norm(d,axis=1)
 return np.r_[y[3:],np.sum(d*(MUS/r**3)[:,None],axis=0)]
def collision(t,y):return float(np.min(np.linalg.norm(np.array([ephem(i,t)[:3] for i in IDS])-y[:3],axis=1)-RS))
collision.terminal=True;collision.direction=0

def hermite(a,b,f):
 h=b[0]-a[0];a=np.array(a[1:]);b=np.array(b[1:]);return (2*f**3-3*f*f+1)*a[:3]+(f**3-2*f*f+f)*h*a[3:]+(-2*f**3+3*f*f)*b[:3]+(f**3-f*f)*h*b[3:]
def sample(fn,start,end,tolerance=.12,max_step=20*DAY):
 """Adaptive Hermite storage, each interval checked at 1/4,1/2,3/4."""
 rows=[];maximum=0
 def split(a,b,depth=0):
  nonlocal maximum
  errs=[np.linalg.norm(hermite(a,b,f)-fn(a[0]+f*(b[0]-a[0]))[:3]) for f in [.25,.5,.75]]
  err=max(errs)
  if (err>tolerance or b[0]-a[0]>max_step) and depth<30:
   m=(a[0]+b[0])/2;c=[m,*fn(m)];split(a,c,depth+1);split(c,b,depth+1)
  else:
   assert err<=tolerance,(err,depth);maximum=max(maximum,err);rows.append(a)
 split([start,*fn(start)],[end,*fn(end)]);rows.append([end,*fn(end)])
 return np.array(rows).tolist(),maximum

def sample_ephem(i,start,end,tolerance=.18):
 """Batch SPK queries keep long moon arcs practical without relaxing accuracy."""
 edges=np.linspace(start,end,513);left=edges[:-1];right=edges[1:];accepted=[];maximum=0.
 for depth in range(30):
  a=ephem(i,left).T;b=ephem(i,right).T;h=(right-left)[:,None];errs=[]
  for f in [.25,.5,.75]:
   p=(2*f**3-3*f*f+1)*a[:,:3]+(f**3-2*f*f+f)*h*a[:,3:]+(-2*f**3+3*f*f)*b[:,:3]+(f**3-f*f)*h*b[:,3:]
   errs.append(np.linalg.norm(p-ephem(i,left+f*(right-left)).T[:,:3],axis=1))
  err=np.max(errs,axis=0);good=(err<=tolerance)&(right-left<=20*DAY)
  if np.any(good):
   accepted.extend(np.column_stack([left[good],a[good]]).tolist());maximum=max(maximum,float(max(err[good])))
  left,right=left[~good],right[~good]
  if not len(left):break
  mid=(left+right)/2;left,right=np.r_[left,mid],np.r_[mid,right]
 else:raise RuntimeError('SPK interpolation failed to converge')
 accepted.append([end,*ephem(i,end)]);accepted.sort(key=lambda x:x[0]);return accepted,maximum

def integrate(y,start,end,rtol):
 sol=solve_ivp(force,(start,end),y,method='DOP853',rtol=rtol,atol=np.r_[np.ones(3)*1e-7,np.ones(3)*1e-14],dense_output=True,max_step=2*DAY,events=collision)
 assert sol.success and len(sol.t_events[0])==0, 'Collision or integrator failure'
 return sol

def build():
 reports=[];objects=[]
 # Twelve-year physical ephemeris paths, explicitly arcs, not fabricated closed ellipses.
 for i,key,name,r in zip(IDS,KEYS,NAMES,RAD):
  print('ephemeris',name,flush=True)
  vec,err=sample_ephem(i,-300*DAY,11*365.25*DAY)
  objects.append(dict(id=key,name=name,radius_km=r,kind='JPL SPK ephemeris',vectors=vec,interpolation_check_km=err))
 j=ephem(599,0);v=j[3:]-ephem(10,0)[3:];P=-v/np.linalg.norm(v);q=j[:3]-ephem(10,0)[:3];Q=q-q.dot(P)*P;Q/=np.linalg.norm(Q)
 missions=[]
 for case in json.loads((R/'data/scenarios.json').read_text()):
  ident,name,rp,vinf,capture=(case[k] for k in ['id','name','periapsis_km','vinf_km_s','capture'])
  assert 2*71492 < rp < 50*71492 and 1 <= vinf <= 30
  print('mission',ident,flush=True)
  vp=np.sqrt(vinf**2+2*GM[599]/rp);y=np.r_[j[:3]+rp*P,j[3:]+vp*Q]
  back=integrate(y,0,-300*DAY,2e-13);back2=integrate(y,0,-300*DAY,3e-14)
  out=y.copy();dv=0
  if capture:
   va=np.sqrt(GM[599]*(2/rp-1/((rp+30*71492)/2)));dv=vp-va;out[3:]-=dv*Q
  duration=(45 if capture else 6*365.25)*DAY
  forward=integrate(out,0,duration,2e-13);forward2=integrate(out,0,duration,3e-14)
  segments=[];errors=[]
  for sol,ref,a,b in [(back,back2,-300*DAY,0),(forward,forward2,0,duration)]:
   ts=np.linspace(a,b,1501);conv=float(np.max(np.linalg.norm(sol.sol(ts)[:3]-ref.sol(ts)[:3],axis=0)))
   vec,interp=sample(lambda t:sol.sol(t),a,b)
   # Additional independent sample locations, not the adaptive subdivision test points.
   extra=max(np.linalg.norm(hermite(x,z,f)-sol.sol(x[0]+f*(z[0]-x[0]))[:3]) for x,z in zip(vec,vec[1:]) for f in [.137,.369,.811])
   assert conv<.5 and extra<.2,(ident,conv,extra)
   segments.append(vec);errors.append(dict(convergence_km=conv,adaptive_interpolation_km=interp,independent_interpolation_km=float(extra),samples=len(vec)))
  mission=dict(id=ident,name=name,kind='Designed N-body spacecraft',radius_km=0,segments=segments,burn_delta_v_km_s=float(dv),epoch_jd_tdb=EPOCH,encounter_target='jupiter',validation=errors,scenario=case,initial_state=segments[0][0],burn_state_before=segments[0][-1],burn_state_after=segments[1][0])
  missions.append(mission);reports.append(dict(id=ident,passed=True,segments=errors,position_continuity_km=float(np.linalg.norm(np.array(segments[0][-1][1:4])-segments[1][0][1:4]))))
 result=dict(epoch_jd_tdb=EPOCH,frame='ICRF / solar-system barycentre',units='km, seconds',objects=objects,missions=missions,coverage=[-300*DAY,11*365.25*DAY],limits='Restricted Newtonian N-body propagation with JPL DE440/JUP365 prescribed massive bodies. Resolves Earth/Moon and Jupiter/Galilean moons; other outer systems use barycentres. No relativity, J2, atmosphere, radiation pressure or navigation covariance. Designed encounters, not historical Voyager trajectories or Earth launch solutions. Numerical convergence is not real-world prediction accuracy. Markers enlarged; body radii physical; surface orientation illustrative.')
 (R/'data/system.json').write_text(json.dumps(result,separators=(',',':')))
 (R/'SYSTEM-VALIDATION.json').write_text(json.dumps(dict(passed=True,ephemerides=len(objects),missions=reports,solver='DOP853',primary_rtol=2e-13,comparison_rtol=3e-14,collision_events='all primary bodies; no detected collision',physical_prediction_accuracy_km=None),indent=2))
if __name__=='__main__':build()
