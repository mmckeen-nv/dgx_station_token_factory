"""Bounded autonomous numerical planner. Real ephemerides, fuel and power bookkeeping.
Initial launch injection is a specified external service; no launch-ascent claim.
Chemical capture uses a checked impulse approximation. Electric/sail thrust is integrated.
"""
import os
os.environ.setdefault('OPENBLAS_NUM_THREADS','1');os.environ.setdefault('OMP_NUM_THREADS','1')
from pathlib import Path
import json,math,time,hashlib,datetime,argparse,concurrent.futures
import numpy as np
from scipy.integrate import solve_ivp
from scipy.optimize import brentq,least_squares
from ephemeris import Ephemeris,R,END,DAY,AU,EPOCH,GM,IDS,RAD
from build_system import sample,hermite
E=None; G0=9.80665;TARGETS={'mercury':1,'venus':2,'mars':4,'jupiter':599,'saturn':6,'uranus':7,'neptune':8};RADIUS=dict(zip(IDS,RAD));NORMAL=np.array([0.,-math.sin(math.radians(23.43928)),math.cos(math.radians(23.43928))])
def init():
 global E
 E=Ephemeris()
def atomic(p,obj):
 tmp=p.with_suffix(p.suffix+'.tmp');tmp.write_text(json.dumps(obj,separators=(',',':'),allow_nan=False));os.replace(tmp,p)
def stump(z):
 if abs(z)<1e-7:return .5-z/24+z*z/720,1/6-z/120+z*z/5040
 if z>0:q=math.sqrt(z);return (1-math.cos(q))/z,(q-math.sin(q))/q**3
 q=math.sqrt(-z);return (math.cosh(q)-1)/(-z),(math.sinh(q)-q)/q**3
def lambert(r1,r2,dt):
 n1=np.linalg.norm(r1);n2=np.linalg.norm(r2);cos=np.clip(r1@r2/n1/n2,-1,1);sin=math.sqrt(1-cos*cos)*(1 if np.cross(r1,r2)@NORMAL>=0 else -1);A=sin*math.sqrt(n1*n2/(1-cos));mu=GM[10]
 def f(z):
  C,S=stump(z);y=n1+n2+A*(z*S-1)/math.sqrt(C)
  if y<0:return float('nan')
  return (y/C)**1.5*S+A*math.sqrt(y)-math.sqrt(mu)*dt
 prev=None
 for z in np.linspace(-4*math.pi**2,4*math.pi**2-.001,350):
  val=f(z)
  if not np.isfinite(val):continue
  if prev is not None and prev[1]*val<=0:
   root=brentq(f,prev[0],z,xtol=1e-12);C,S=stump(root);y=n1+n2+A*(root*S-1)/math.sqrt(C);g=A*math.sqrt(y/mu);return (r2-(1-y/n1)*r1)/g
  prev=(z,val)
 raise ValueError('No single-revolution Lambert solution in requested window')
def rhs(craft,launch,rtol=None):
 dry=craft['dry_mass_kg'];p=craft['propulsion'];power=craft['power'];duration=craft['planning']['thrust_days']*DAY
 def fun(t,y):
  a=E.acceleration(t,y[:3]);mdot=0.;mode=craft['mission_mode'];solar=y[:3]-E.pos(10,t);r=np.linalg.norm(solar);radial=solar/r;v=y[3:6]-E.state(10,t)[3:];tangent=v-radial*(v@radial);tangent/=np.linalg.norm(tangent)
  if mode=='sail':
   # Ideal specular flat sail; pitch 35 deg off radial, oriented for prograde or normal acceleration.
   lateral=NORMAL if craft['planning']['steering']=='normal' else tangent
   normal=radial*math.cos(math.radians(35))+lateral*math.sin(math.radians(35));normal/=np.linalg.norm(normal);T=2*4.56e-6*craft['model']['sail_side_m']**2*(AU/r)**2*(normal@radial)**2;a+=T/max(y[6],dry)/1000*normal
  if mode=='electric' and t<=duration and y[6]>dry+.00001:
   watts=max(0,power['solar_W_at_1AU']*(AU/r)**2+power['radioisotope_W']-power['hotel_W']);T=min(p['max_thrust_N'],2*p['efficiency']*watts/(p['specific_impulse_s']*G0));direction=NORMAL if craft['planning']['steering']=='normal' else -tangent if craft['planning']['steering']=='retrograde' else tangent
   a+=direction*T/y[6]/1000;mdot=-T/(p['specific_impulse_s']*G0)
  return np.r_[y[3:6],a,mdot]
 return fun

def run_ivp(craft,y,a,b,rtol=2e-12,dense=True):
 # Galilean translation: reduce position magnitudes around the encounter without
 # introducing approximate ephemeris accelerations or changing the force model.
 target=TARGETS.get(craft['target']);ref_t=craft.get('_frame_time_s',a)
 ref=E.state(target,ref_t) if target else E.state(10,(a+b)/2)
 if not target:ref_t=(a+b)/2
 def absolute(t,z):
  z=np.asarray(z).copy()
  if z.ndim==1:z[:3]+=ref[:3]+ref[3:]*(t-ref_t);z[3:6]+=ref[3:]
  else:z[:3]+=ref[:3,None]+ref[3:,None]*(np.asarray(t)[None,:]-ref_t);z[3:6]+=ref[3:,None]
  return z
 initial=np.asarray(y).copy();initial[:3]-=ref[:3]+ref[3:]*(a-ref_t);initial[3:6]-=ref[3:]
 physical=rhs(craft,a)
 def fun(t,z):
  value=physical(t,absolute(t,z));value[:3]-=ref[3:];return value
 def collision(t,z):
  xyz=absolute(t,z)[:3];return min(np.linalg.norm(E.pos(i,t)-xyz)-rad for i,rad in zip(IDS,RAD))
 collision.terminal=True;collision.direction=-1
 sol=solve_ivp(fun,(a,b),initial,method='DOP853',rtol=rtol,atol=np.r_[np.ones(3)*1e-9,np.ones(3)*1e-14,1e-8],dense_output=dense,max_step=craft.get("_max_step_days",5)*DAY,events=collision)
 if not sol.success or sol.t[-1]<b-.01:raise ValueError('Integrator failed or body collision terminated trajectory')
 sol.y=absolute(sol.t,sol.y)
 if dense:
  relative_solution=sol.sol;sol.sol=lambda t:absolute(t,relative_solution(t))
 return sol

def plan(c):
 sun=E.state(10,0);earth=E.state(399,0);radial=(earth[:3]-sun[:3]);radial/=np.linalg.norm(radial);r0=earth[:3]-radial*.01*AU;mass=c['wet_mass_kg']
 if c['mission_mode'] in ['electric','sail']:
  # Co-orbital injected state; the actual thrust law, power and mass drive its future path.
  return dict(start_state=np.r_[r0,earth[3:],mass].tolist(),method='Co-orbital injection + integrated thrust-law plan',target_time_s=None,injection_C3_km2_s2=0.,targeting_residual_km=None,candidates=[])
 target=TARGETS[c['target']];pref=c['planning']['preferred_transfer_years']*365.25*DAY;rad=RADIUS[target]*c['planning']['encounter_radii'];candidates=[]
 for factor in [.78,.9,1.,1.12,1.25]:
  tof=min(END-45*DAY,max(70*DAY,pref*factor));body=E.state(target,tof);targetrel=body[:3]-E.pos(10,tof)
  try:
   v=lambert(r0-sun[:3],targetrel,tof)+sun[3:];vrel=v-earth[3:];c3=float(vrel@vrel);candidates.append((c3,tof,v))
  except ValueError:pass
 if not candidates:raise ValueError('No transfer candidates')
 c3,tof,v0=min(candidates,key=lambda x:x[0]);c['_frame_time_s']=tof;body=E.state(target,tof);incoming=lambert(r0-sun[:3],body[:3]-E.pos(10,tof),tof);P=np.cross(NORMAL,incoming-body[3:]);P/=np.linalg.norm(P);goal=body[:3]+P*rad
 # Recompute the Lambert seed at an offset target, then correct against the N-body equations.
 v0=lambert(r0-sun[:3],goal-E.pos(10,tof),tof)+sun[3:]
 def residual(v):
  try:return (run_ivp(c,np.r_[r0,v,mass],0,tof,rtol=3e-13,dense=False).y[:3,-1]-goal)/1000
  except ValueError:return np.ones(3)*1e9
 ls=least_squares(residual,v0,diff_step=1e-7,xtol=1e-10,ftol=1e-10,gtol=1e-9,max_nfev=45,x_scale='jac');miss=float(np.linalg.norm(residual(ls.x))*1000);c3=float(np.sum((ls.x-earth[3:])**2))
 return dict(start_state=np.r_[r0,ls.x,mass].tolist(),method='Lambert window search + N-body shooting correction',target_time_s=float(tof),target_point_km=goal.tolist(),injection_C3_km2_s2=c3,targeting_residual_km=miss,candidates=[{'C3_km2_s2':float(x[0]),'transfer_days':float(x[1]/DAY)} for x in candidates],optimizer_evaluations=ls.nfev)

def simulate(c,p,rtol=3e-14):
 c['_max_step_days']=(.25 if rtol<2.5e-14 else .5) if c.get('_refine_steps') or c['id']=='voyager-pathfinder' else 5;c['_frame_time_s']=p['target_time_s'] or 0;initial=np.array(p['start_state']);phases=[];burns=[];target=TARGETS.get(c['target']);tof=p['target_time_s'];status=[]
 if tof and c['mission_mode']=='capture':
  approach=run_ivp(c,initial,0,min(END,tof+6*DAY),rtol)
  def radial(t):z=approach.sol(t)[:6]-E.state(target,t);return float(z[:3]@z[3:])
  grid=np.linspace(max(0,tof-6*DAY),min(END,tof+6*DAY),160);roots=[]
  for a,b in zip(grid,grid[1:]):
   if radial(a)<0 and radial(b)>=0:roots.append(brentq(radial,a,b))
  bt=min(roots,key=lambda t:abs(t-tof)) if roots else tof;pre=approach.sol(bt);body=E.state(target,bt);rel=pre[:6]-body;r=np.linalg.norm(rel[:3]);normal=np.cross(rel[:3],rel[3:]);normal/=np.linalg.norm(normal);tangent=np.cross(normal,rel[:3]/r);ra=max(r*2,RADIUS[target]*40);desired=body[3:]+tangent*math.sqrt(GM[target]*(2/r-2/(r+ra)));dv=desired-pre[3:6];amount=np.linalg.norm(dv);isp=c['propulsion']['specific_impulse_s'];after=pre[6]*math.exp(-amount*1000/(isp*G0));seconds=(pre[6]-after)*isp*G0/max(c['propulsion']['max_thrust_N'],1)
  if after>=c['dry_mass_kg'] and seconds<.05*r/max(np.linalg.norm(rel[3:]),1):
   post=pre.copy();post[3:6]=desired;post[6]=after;phases=[(0,bt,approach),(bt,END,run_ivp(c,post,bt,END,rtol))];burns.append(dict(time_s=bt,delta_v_km_s=amount,vector_km_s=dv.tolist(),mass_before_kg=float(pre[6]),mass_after_kg=float(after),estimated_duration_s=seconds,model='Impulse approximation; duration <5% periapsis timescale'))
  else:status.append('Capture is infeasible under current fuel/thrust limits; flyby retained for replanning')
 if not phases:
  if c['mission_mode']=='electric':
   cut=min(END,c['planning']['thrust_days']*DAY);first=run_ivp(c,initial,0,cut,rtol);phases=[(0,cut,first),(cut,END,run_ivp(c,first.y[:,-1],cut,END,rtol))]
  else:phases=[(0,END,run_ivp(c,initial,0,END,rtol))]
 return phases,burns,status

def process(c):
 ident=c['id'];root=R/'runs'/ident;root.mkdir(parents=True,exist_ok=True);lock=root/'active.lock'
 try:fd=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
 except FileExistsError:return {'id':ident,'status':'locked'}
 os.write(fd,str(os.getpid()).encode());os.close(fd)
 def progress(stage,**kw):atomic(root/'progress.json',dict(id=ident,stage=stage,updated_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),**kw))
 try:
  if (R/'STOP').exists():raise ValueError('Operator STOP hold present')
  progress('planning');p=plan(c);atomic(root/'flight-plan.json',p);progress('simulating');phases,burns,notes=simulate(c,p)
  # Same initial plan, tighter integration tolerance; never replan the reference run.
  progress('validating');reference,rb,rn=simulate(c,p,2.3e-14);segments=[];mass=[];checks=[]
  for a,b,sol in phases:
   vec,interp=sample(lambda t:sol.sol(t)[:6],a,b,tolerance=.10)
   ts=np.linspace(a,b,1201)
   def ref(t):
    for aa,bb,ss in reference:
     if aa-1e-5<=t<=bb+1e-5:return ss.sol(t)
    raise ValueError('Reference coverage gap')
   # Capture time refinement can differ; compare away from the impulse discontinuity.
   ts=np.array([t for t in ts if all(abs(t-x['time_s'])>60 for x in burns+rb)])
   err=float(max(np.linalg.norm(sol.sol(t)[:3]-ref(t)[:3]) for t in ts));extra=max(np.linalg.norm(hermite(x,z,f)-sol.sol(x[0]+f*(z[0]-x[0]))[:3]) for x,z in zip(vec,vec[1:]) for f in [.137,.369,.811])
   checks.append(dict(convergence_km=err,independent_interpolation_km=float(extra),adaptive_interpolation_km=interp));segments.append(vec);mass.extend([[r[0],float(sol.sol(r[0])[6])] for r in vec])
  numerical=max(x['convergence_km']+x['independent_interpolation_km'] for x in checks)<1
  mass_min=min(m[1] for m in mass);budget_ok=mass_min>=c['dry_mass_kg']-.01
  target_ok=p['targeting_residual_km'] is None or p['targeting_residual_km']<100
  launcher_ok=p['injection_C3_km2_s2']<=c['planning']['max_injection_C3_km2_s2'];requirements_ok=target_ok and launcher_ok and not notes and budget_ok
  result=dict(id=ident,name=c['name'],kind='Agent mission simulation',radius_km=0,specifications=c,plan=p,segments=segments,burns=burns,mass_samples=mass,validation=checks,numerical_passed=numerical,mission_requirements_passed=requirements_ok,notes=notes,frame='ICRF / solar-system barycentric',epoch_jd_tdb=EPOCH,coverage=[0,END],model_url='models/'+ident+'.glb',status='validated' if numerical and requirements_ok else 'needs-replanning',target=c['target'],full_path=True)
  atomic(root/'result.json',result);atomic(root/'validation.json',dict(numerical_passed=numerical,requirements_passed=requirements_ok,fuel_budget_passed=budget_ok,targeting_passed=target_ok,launcher_passed=launcher_ok,checks=checks,notes=notes));progress('complete',status=result['status']);return {'id':ident,'status':result['status'],'max_convergence_km':max(x['convergence_km'] for x in checks),'target_miss_km':p['targeting_residual_km']}
 except Exception as e:progress('failed',error=str(e));return {'id':ident,'status':'failed','error':str(e)}
 finally:lock.unlink(missing_ok=True)
if __name__=='__main__':
 ap=argparse.ArgumentParser();ap.add_argument('--id');ap.add_argument('--workers',type=int,default=2);a=ap.parse_args();fleet=json.loads((R/'data/fleet-specifications.json').read_text());fleet=[c for c in fleet if not a.id or c['id']==a.id]
 with concurrent.futures.ProcessPoolExecutor(max_workers=max(1,min(a.workers,4)),initializer=init) as pool:
  for row in pool.map(process,fleet):print(json.dumps(row),flush=True)
