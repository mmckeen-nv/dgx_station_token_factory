"""Gaia ICRS astrometry with Astropy space motion, not decorative star positions."""
from pathlib import Path
import json,numpy as np
from astropy.coordinates import SkyCoord
from astropy.time import Time
import astropy.units as u
R=Path(__file__).resolve().parent.parent
raw=json.loads((R/'data/stars.json').read_text());stars=raw['stars']
def col(k,default=0):return np.array([s[k] if s[k] is not None else default for s in stars])
c=SkyCoord(ra=col('ra')*u.deg,dec=col('dec')*u.deg,distance=(1000/col('parallax'))*u.pc,pm_ra_cosdec=col('pmra')*u.mas/u.yr,pm_dec=col('pmdec')*u.mas/u.yr,radial_velocity=col('radial_velocity')*u.km/u.s,obstime=Time(2016.,format='jyear',scale='tcb'),frame='icrs')
start=Time('2026-11-03T00:00:00',scale='tdb');end=Time('2041-11-03T00:00:00',scale='tdb');seconds=(end-start).to_value(u.s)
p0=c.apply_space_motion(new_obstime=start).cartesian.xyz.to_value(u.km).T;p1=c.apply_space_motion(new_obstime=end).cartesian.xyz.to_value(u.km).T;v=(p1-p0)/seconds
errors=[]
for f in [.123,.5,.823]:
 expected=c.apply_space_motion(new_obstime=start+seconds*f*u.s).cartesian.xyz.to_value(u.km).T;actual=p0+v*(seconds*f);a=actual/np.linalg.norm(actual,axis=1)[:,None];b=expected/np.linalg.norm(expected,axis=1)[:,None];errors.append(float(np.max(np.linalg.norm(np.cross(a,b),axis=1))*206264806.247))
rows=[dict(source_id=s['source_id'],position_km=p.tolist(),velocity_km_s=vv.tolist(),magnitude=s['phot_g_mean_mag'],color=s['bp_rp'],radial_velocity_assumed_zero=s['radial_velocity'] is None) for s,p,vv in zip(stars,p0,v)]
report=dict(stars=len(rows),epoch_jd_tdb=float(start.jd),coverage_seconds=[0,seconds],maximum_midpoint_angular_difference_mas=max(errors),missing_radial_velocity=sum(r['radial_velocity_assumed_zero'] for r in rows),passed=max(errors)<.1,limits='Gaia DR3 ICRS astrometric directions, propagated proper motion and observer parallax. Missing radial velocities assumed zero. No aberration, light deflection, atmospheric refraction, binary motion, or apparent-sky claim. Catalogue uncertainty remains; this is a selected 3000-star subset, not a complete sky.')
assert report['passed'],report
(R/'data/star-field.json').write_text(json.dumps(dict(**report,stars=rows) if False else {**report,'catalogue':rows},separators=(',',':')))
(R/'STAR-VALIDATION.json').write_text(json.dumps(report,indent=2));print(json.dumps(report))
