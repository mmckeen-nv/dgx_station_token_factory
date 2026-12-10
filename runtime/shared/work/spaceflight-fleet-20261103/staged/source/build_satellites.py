"""Propagate one real OMM snapshot and a deterministic synthetic population offline."""
from pathlib import Path
import datetime,hashlib,json,math,random
from sgp4.api import Satrec,jday,SGP4_ERRORS
from sgp4 import omm,__version__
ROOT=Path(__file__).resolve().parent.parent;DATA=ROOT/'data';SEED=20261103
FAMILIES=[('LEO',48),('Polar LEO',32),('MEO',32),('GEO-like',16),('GTO',16),('HEO',16)]

def propagate(fields,ident,name,classification,family):
 sat=Satrec();omm.initialize(sat,fields)
 epoch=datetime.datetime.fromisoformat(fields['EPOCH']).replace(tzinfo=datetime.timezone.utc)
 vectors=[]
 for seconds in range(0,86401,120):
  dt=epoch+datetime.timedelta(seconds=seconds);jd,fr=jday(dt.year,dt.month,dt.day,dt.hour,dt.minute,dt.second+dt.microsecond/1e6)
  error,r,v=sat.sgp4(jd,fr)
  if error:raise ValueError(name+': '+SGP4_ERRORS[error])
  if not all(math.isfinite(x) for x in (*r,*v)) or math.sqrt(sum(x*x for x in r))<6378.135:raise ValueError('Invalid satellite state')
  vectors.append([seconds,*[round(x,6) for x in (*r,*v)]])
 return {'id':ident,'name':name,'category':'satellite','family':family,'classification':classification,'epoch_utc':epoch.isoformat(),'timescale':'UTC','frame':'TEME','center':'Earth','units':'km; km/s','columns':['seconds_since_epoch_utc','x','y','z','vx','vy','vz'],'vectors':vectors,'source_elements':fields,'propagator':'SGP4/SDP4 '+__version__+' / WGS72','realtime':False,'outside_coverage':'unavailable; no extrapolation in display'}

def main():
 raw=(DATA/'iss-omm.json').read_bytes();fields=json.loads(raw)[0];assert fields['NORAD_CAT_ID']==25544
 iss=propagate(fields,'iss','ISS (ZARYA)','real_object_propagated','LEO')
 iss['provenance']={'provider':'CelesTrak','url':'https://celestrak.org/NORAD/elements/gp.php?CATNR=25544&FORMAT=JSON','source_sha256':hashlib.sha256(raw).hexdigest(),'snapshot_saved_at_utc':datetime.datetime.fromtimestamp((DATA/'iss-omm.json').stat().st_mtime,datetime.timezone.utc).isoformat(),'elements_epoch_utc':fields['EPOCH'],'note':'Fitted mean elements propagated locally, not live station telemetry; maneuvers and drag changes are not known.'}
 rng=random.Random(SEED);objects=[iss];count=0
 for family,n in FAMILIES:
  for i in range(n):
   if family in ['LEO','Polar LEO']:
    hp=rng.uniform(350,1500);ha=hp+rng.uniform(5,100);inc=rng.uniform(80,100) if family=='Polar LEO' else rng.uniform(0,75)
   elif family=='MEO':hp=rng.uniform(3000,27000);ha=hp+rng.uniform(20,700);inc=rng.uniform(20,70)
   elif family=='GEO-like':hp=35786-rng.uniform(0,20);ha=35786+rng.uniform(0,20);inc=rng.uniform(0,.2)
   elif family=='GTO':hp=rng.uniform(250,600);ha=35786;inc=rng.uniform(5,30)
   else:hp=rng.uniform(500,1500);ha=rng.uniform(38000,60000);inc=rng.uniform(62,65)
   rp,ra=6378.135+hp,6378.135+ha;a=(rp+ra)/2;e=(ra-rp)/(ra+rp);count+=1
   f={'OBJECT_NAME':'SYNTHETIC '+family+' '+str(i+1),'OBJECT_ID':'2026-000A','NORAD_CAT_ID':60000+count,'CLASSIFICATION_TYPE':'U','EPOCH':fields['EPOCH'],'EPHEMERIS_TYPE':0,'ELEMENT_SET_NO':1,'REV_AT_EPOCH':0,'BSTAR':0,'MEAN_MOTION_DOT':0,'MEAN_MOTION_DDOT':0,'ECCENTRICITY':e,'MEAN_MOTION':math.sqrt(398600.8/a**3)*86400/(2*math.pi),'INCLINATION':inc,'RA_OF_ASC_NODE':rng.uniform(0,360),'ARG_OF_PERICENTER':rng.uniform(0,360),'MEAN_ANOMALY':rng.uniform(0,360)}
   obj=propagate(f,'synthetic-'+str(count),f['OBJECT_NAME'],'synthetic_simulation',family)
   obj['provenance']={'seed':SEED,'internal_numeric_id_only':True,'is_catalog_object':False,'design_perigee_altitude_km':hp,'design_apogee_altitude_km':ha,'note':'Invented mean elements for educational traffic simulation. Numeric SGP4 ID is internal, not a real NORAD identity. GEO-like does not guarantee longitude station keeping. No collision avoidance or atmospheric-lifetime claim.'};objects.append(obj)
 out={'schema_version':1,'state':'staged_not_activated','objects':objects,'synthetic_seed':SEED,'synthetic_count':count,'real_count':1,'independent_of_horizons':'TEME/UTC positions must not be combined with ICRF/TDB coordinates without an explicit tested transform.'}
 (DATA/'satellites.json').write_text(json.dumps(out,separators=(',',':'),allow_nan=False))
 print(json.dumps({'real':1,'synthetic':count,'computed_states':sum(len(x['vectors']) for x in objects),'families':dict(FAMILIES),'sgp4_errors':0}))
if __name__=='__main__':main()
