"""Finite, zero-pressure accumulating conveyor lanes. CPU flow model, not drive FEA.
Each BOM unit occupies one standardized carrier; lane is grade separated from AGVs.
Costs are explicit simulation assumptions, not vendor quotations.
"""
import math
from copy import deepcopy
from layout_rules import validate as validate_floor

CATALOG = {
 'parts': dict(max_speed_m_s=1.0, min_pitch_m=1.0, installed_usd_per_m=1800, terminal_usd=8000),
 'pallet': dict(max_speed_m_s=.5, min_pitch_m=2.0, installed_usd_per_m=3500, terminal_usd=18000),
 'vehicle': dict(max_speed_m_s=.25, min_pitch_m=7.0, installed_usd_per_m=8000, terminal_usd=45000),
}
def length(p,b):return (len(b['cells'])-1)*p['floor']['tile_m']
def capacity(p,b):return math.floor(length(p,b)/b['pitch_m'])+1
def validate(p):
 belts=p.get('conveyors',[])
 if not isinstance(belts,list) or len(belts)>128:raise ValueError('conveyors must be a list of at most 128 lanes')
 routes={(r['from'],r['to'],r['item']):r['cells'] for r in p['floor']['routes']}
 ids=set();occupied=set()
 for b in belts:
  if not isinstance(b.get('id'),str) or not b['id'] or b['id'] in ids:raise ValueError('Unique conveyor id required')
  ids.add(b['id']);kind=b.get('class');rate=CATALOG.get(kind)
  if not rate:raise ValueError('Conveyor class must be parts, pallet or vehicle')
  for k,low,high in [('speed_m_s',.01,rate['max_speed_m_s']),('pitch_m',rate['min_pitch_m'],30)]:
   v=b.get(k)
   if type(v) not in (int,float) or not math.isfinite(v) or not low<=v<=high:raise ValueError('Invalid conveyor '+k)
  items=b.get('items')
  if not isinstance(items,list) or not items or len(set(items))!=len(items):raise ValueError('Conveyor items must be a nonempty unique list')
  cells=b.get('cells',[])
  if len(cells)<2 or any(not isinstance(c,list) or len(c)!=2 or any(type(n)!=int for n in c) for c in cells):raise ValueError('Conveyor requires ordered route cells')
  if any(abs(a[0]-z[0])+abs(a[1]-z[1])!=1 for a,z in zip(cells,cells[1:])):raise ValueError('Conveyor cells must be orthogonally adjacent')
  footprint=set(map(tuple,cells))
  if len(footprint)!=len(cells) or occupied & footprint:raise ValueError('Conveyor lanes cannot overlap or loop')
  occupied.update(footprint)
  for item in items:
   key=(b.get('from'),b.get('to'),item)
   if key not in routes:raise ValueError('Conveyor must bind an existing material edge')
   # A lane may have its own route and terminals, including parallel lanes
   # for the same material edge. Reuse all spatial/port/aisle safeguards.
   if routes[key]!=cells:
    floor=deepcopy(p['floor'])
    for route in floor['routes']:
     if (route['from'],route['to'],route['item'])==key:route['cells']=cells
    validate_floor(floor,p['network'])
   vehicle=any(w in item.lower() for w in ('body_','married_','trimmed_','powertrain_installed','assembled_','calibrated_','tested_','chassis_assembly',':passed'))
   if vehicle and kind!='vehicle':raise ValueError('Vehicle/body transport requires vehicle conveyor class')
   if any(w in item.lower() for w in ('battery_pack','steel_coil','motor_module','battery_module')) and kind=='parts':raise ValueError('Heavy pack/coil/motor transport requires pallet or vehicle conveyor class')
  if length(p,b)<b['pitch_m']:raise ValueError('Lane is shorter than one load pitch')
 return p

def quote(old,new):
 prior={b['id']:b for b in (old or {}).get('conveyors',[])};rows=[]
 for b in new.get('conveyors',[]):
  rate=CATALOG[b['class']];value=math.ceil(length(new,b)*rate['installed_usd_per_m']+2*rate['terminal_usd'])
  previous=prior.get(b['id'])
  if previous==b:continue
  # Reconfigured lanes are replaced/recommissioned, no free upgrades or resale credits.
  rows.append(dict(node=b['id'],shop='conveyor',reason='installed lane and terminals' if previous is None else 'lane replacement/recommissioning',cost_usd=value))
 return rows

def advance(p,s,t,add,free):
 """Move oldest load first; loads stop one pitch behind a blocked head."""
 for b in p.get('conveyors',[]):
  stats=s.setdefault('conveyor_stats',{}).setdefault(b['id'],dict(admitted=0,delivered=0,blocked_load_seconds=0))
  loads=[x for x in s['transit'] if x.get('conveyor')==b['id']]
  loads.sort(key=lambda x:x['sequence']);limit=length(p,b)
  for trip in loads:
   previous=trip['position_m'];trip['previous_position_m']=previous
   trip['position_m']=min(limit,previous+b['speed_m_s']);trip['position_at']=t
   trip['blocked']=trip['position_m']==previous
   if trip['blocked']:stats['blocked_load_seconds']+=1
   if trip['position_m']>=length(p,b) and free(trip['to'],trip['item'])>=trip['qty']:
    add(trip['to'],trip['item'],trip['qty']);s['transit'].remove(trip)
    stats['delivered']+=trip['qty']
    trip['end_t']=t;s['recentTrips'].append(trip)
   else:limit=max(0,trip['position_m']-b['pitch_m'])

def admit(p,s,b,e,t,available,needed,add,release):
 loads=[x for x in s['transit'] if x.get('conveyor')==b['id']]
 if available<1 or needed<1 or len(loads)>=capacity(p,b) or any(x['position_m']<b['pitch_m'] for x in loads):return False
 add(e['from'],e['item'],-1)
 release(e['from'],e['item'])
 stats=s.setdefault('conveyor_stats',{}).setdefault(b['id'],dict(admitted=0,delivered=0,blocked_load_seconds=0));stats['admitted']+=1
 seq=s.get('conveyor_sequence',0)+1;s['conveyor_sequence']=seq
 s['transit'].append(dict(e,t=t,end_t=t+length(p,b)/b['speed_m_s'],qty=1,cells=b['cells'],conveyor=b['id'],sequence=seq,position_m=0,previous_position_m=0,position_at=t,blocked=False))
 return True

def view(p,s):
 return [dict(b,**s.get('conveyor_stats',{}).get(b['id'],{}),length_m=length(p,b),capacity=capacity(p,b),occupied=sum(x.get('conveyor')==b['id'] for x in s['transit']),blocked=sum(x.get('conveyor')==b['id'] and x.get('blocked',False) for x in s['transit'])) for b in p.get('conveyors',[])]
