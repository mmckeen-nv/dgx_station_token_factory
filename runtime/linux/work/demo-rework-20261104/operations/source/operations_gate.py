"""Independent geometric/data integrity checks, not engineering/code certification."""
import json,math,argparse
from pathlib import Path

def check(d):
 errors=[];warnings=[]
 def need(ok,message):
  if not ok:errors.append(message)
 def finite(x):return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)
 kind=d.get('kind','factory' if 'site'in d else 'logistics')
 if kind=='factory':
  site=d.get('site',{});w=site.get('width_m',0);h=site.get('depth_m',0);need(finite(w) and w>0 and finite(h) and h>0,'Positive metre-valued building envelope required')
  zones=d.get('zones',[]);need(bool(zones),'No authored facility layout; cannot accept a scheduling-only baseline')
  ids=set()
  for z in zones:
   need(z.get('id') not in ids,'Duplicate zone ID');ids.add(z.get('id'));v=[z.get(k) for k in ['x_m','y_m','width_m','depth_m']]
   if not all(finite(x) for x in v):errors.append('Zone geometry missing/nonfinite: '+str(z.get('id')));continue
   x,y,zw,zh=v;need(zw>0 and zh>0,'Positive workcell area: '+str(z.get('id')));need(x>=0 and y>=0 and x+zw<=w+1e-6 and y+zh<=h+1e-6,'Zone outside site: '+str(z.get('id')))
  for i,a in enumerate(zones):
   for b in zones[i+1:]:
    try:overlap=min(a['x_m']+a['width_m'],b['x_m']+b['width_m'])-max(a['x_m'],b['x_m'])>1e-6 and min(a['y_m']+a['depth_m'],b['y_m']+b['depth_m'])-max(a['y_m'],b['y_m'])>1e-6
    except (KeyError,TypeError):continue
    if overlap and not a.get('overlay') and not b.get('overlay'):errors.append('Overlapping floor allocations: '+str(a['id'])+'/'+str(b['id']))
  for p in d.get('paths',[]):need(p.get('from') in ids and p.get('to') in ids,'Material path references an unknown zone')
  warnings.append('No building/fire/process safety compliance or real-world production capacity is certified by this geometric check.')
 else:
  nodes=d.get('nodes',[]);ids={n.get('id') for n in nodes};need(bool(nodes),'No geographic network');need(len(ids)==len(nodes),'Duplicate network node ID');lanes=d.get('lanes',[]);lane_ids={l.get('id') for l in lanes}
  for n in nodes:need(finite(n.get('lat')) and -90<=n['lat']<=90 and finite(n.get('lon')) and -180<=n['lon']<=180,'Invalid node coordinates: '+str(n.get('id')))
  for l in lanes:need(l.get('from') in ids and l.get('to') in ids,'Lane references unknown node')
  for s in d.get('scenarios',[]):
   m=s.get('metrics',{});need(abs(m.get('conservation_error',0))<1e-6,'Recorded cargo conservation failure');need(m.get('capacity_violations',0)==0,'Recorded capacity violations')
   for q in s.get('shipments',[]):
    need(q.get('from') in ids and q.get('to') in ids,'Shipment references unknown node');need(all(x in lane_ids for x in q.get('lane_ids',[])),'Shipment references unknown lane');need(q.get('arrive_day',-1)>=q.get('depart_day',0),'Shipment arrives before departure');need(q.get('units',-1)>=0,'Negative shipment quantity')
  warnings.append('Capacity and conservation summaries require independent raw-ledger replay; map geography is not route navigability validation.')
 return {'passed':not errors,'errors':errors,'warnings':warnings,'scope':'Publication integrity only, not scientific or engineering acceptance'}
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('input',type=Path);p.add_argument('--output',type=Path);a=p.parse_args();d=check(json.loads(a.input.read_text()));s=json.dumps(d,indent=2);print(s)
 if a.output:a.output.write_text(s)
 raise SystemExit(0 if d['passed'] else 1)
