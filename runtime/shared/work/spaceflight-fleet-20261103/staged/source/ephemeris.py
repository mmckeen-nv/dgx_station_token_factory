"""Offline JPL cache, split TDB dates, km and seconds. No random sky or fake orbits."""
from pathlib import Path
import json,datetime
import numpy as np
from scipy.interpolate import CubicHermiteSpline
from build_system import ephem,IDS,GM,R,DAY,EPOCH,AU,RAD,KEYS,NAMES,sample_ephem
END=(datetime.datetime(2041,11,3)-datetime.datetime(2026,11,3)).days*DAY
STEPS={10:DAY,1:3*3600,2:6*3600,399:3*3600,301:2*3600,4:12*3600,599:3600,501:600,502:1200,503:1800,504:3600,6:DAY,7:2*DAY,8:2*DAY,9:2*DAY}

def build_cache():
 arrays={};checks=[]
 for i in IDS:
  ts=np.r_[np.arange(0,END,STEPS[i]),END];vals=np.concatenate([ephem(i,x).T for x in np.array_split(ts,max(1,len(ts)//20000))]);sp=CubicHermiteSpline(ts,vals[:,:3],vals[:,3:]);test=np.linspace(0,END,2003)+17.123;test=test[test<END];err=float(max(np.linalg.norm(sp(test)-ephem(i,test).T[:,:3],axis=1)))
  assert err<.02,(i,err)
  arrays['t'+str(i)]=ts;arrays['s'+str(i)]=vals;checks.append({'body':i,'step_s':STEPS[i],'independent_position_check_km':err,'samples':len(ts)});print('force cache',i,err,flush=True)
 np.savez_compressed(R/'data/force-cache.npz',**arrays)
 (R/'EPHEMERIS-VALIDATION.json').write_text(json.dumps({'start_tdb':'2026-11-03T00:00:00','end_tdb':'2041-11-03T00:00:00','checked_positions':checks,'passed':True},indent=2))
 # Keep complete physical planetary paths. Dense moons are loaded only in the data, not all drawn.
 objects=[]
 for i,key,name,rad in zip(IDS,KEYS,NAMES,RAD):
  vec,err=sample_ephem(i,0,END,.18);objects.append(dict(id=key,name=name,radius_km=rad,kind='JPL SPK ephemeris',vectors=vec,interpolation_check_km=err))
 (R/'data/planets.json').write_text(json.dumps(objects,separators=(',',':')))
class Ephemeris:
 def __init__(self):
  z=np.load(R/'data/force-cache.npz');self.splines={i:CubicHermiteSpline(z['t'+str(i)],z['s'+str(i)][:,:3],z['s'+str(i)][:,3:],extrapolate=False) for i in IDS};self.mu=np.array([GM[i] for i in IDS])
 def pos(self,i,t):return self.splines[i](t)
 def state(self,i,t):return np.r_[self.splines[i](t),self.splines[i](t,1)]
 def acceleration(self,t,r):
  d=np.array([self.pos(i,t) for i in IDS])-r;rr=np.linalg.norm(d,axis=1);return np.sum(d*(self.mu/rr**3)[:,None],axis=0)
if __name__=='__main__':build_cache()
