"""Prospective operating-cost ledger for legacy and mixed-model factories.
Scenario rate card prices existing recipe units, not imaginary physical quantities.
"""
import math
CARD={
 'steel_coil':(45,'legacy blanking-input lot; mass unspecified'),
 'aluminum_coil':(60,'legacy blanking-input lot; mass unspecified'),
 'battery_module':(8000,'legacy traction battery bundle consumed per chassis; not an individual cell module'),
 'motor_module':(1500,'purchased drive-unit bundle'),
 'wheel_module':(200,'wheel/tire assembly'),
 'electronics_module':(900,'vehicle electronics bundle'),
 'glass_module':(400,'vehicle glazing set'),
 'polymer_card':(15,'door-card substrate'),
 'trim_fabric':(10,'door-card upholstery cut'),
 'interior_module':(2000,'dashboard and seating component set'),
}
BASIS='Operator scenario estimate in USD per existing BOM unit; not a supplier quote. Replace with worker-sourced units and prices.'
LABOR=46.30
LABOR_BASIS='Historical BLS June 2025 manufacturing total compensation benchmark, $46.30/hour; scenario assumption for every staffed human pool, not current plant payroll.'
POWER={'blanking':25,'stamping':60,'body_weld':35,'paint':120,'trim':5,'chassis':12,'marriage':15,'final_assembly':8,'test':20,'receiving':3,'shipping':3}
def rate(p,item):
 r=p['raw_materials'][item]
 if r.get('unit_cost') is not None:return {'unit_cost':r['unit_cost'],'unit':r.get('unit','unspecified'),'price_basis':r.get('price_basis','Worker supplied')}
 if item in CARD:
  price,unit=CARD[item];return {'unit_cost':price,'unit':unit,'price_basis':BASIS}
 return {'unit_cost':None,'unit':r.get('unit','unspecified'),'price_basis':'Unpriced: worker must supply unit_cost and price_basis'}
def prepare(p,s):
 if 'cost_ledger' not in s:
  s['cost_ledger']={'started_at':s['time'],'starting_shipped':s['shipped'],'revenue':0.,'material_cash':0.,'labor_cash':0.,'utility_cash':0.,'material_spend':{},'labor_spend':{},'unpriced_receipts':{},'energy_kwh':0.,'rate_card':'scenario-v1','opening_raw_inventory':{i:sum(v.get(i,0) for v in s['stock'].values())+sum(e['qty'] for e in s['transit'] if e['item']==i) for i in p['raw_materials']}}
 return s['cost_ledger']
def tick(p,s):
 b=prepare(p,s)
 for name,r in p['resources'].items():
  if r.get('human') and not s.get('enterprise_version'):
   q=r['count']*r.get('hourly_cost',LABOR)/3600;b['labor_cash']+=q;b['labor_spend'][name]=b['labor_spend'].get(name,0)+q
 shops={n['id']:n.get('shop') for n in p['network']['nodes']}
 for job in s['jobs'].values():
  kw=job.get('power_kw')
  if kw is None:kw=POWER.get(shops.get(job['node']),5)
  energy=kw/3600;b['energy_kwh']+=energy;b['utility_cash']+=energy*p.get('electricity_per_kwh',.12)
def received(p,s,item,qty):
 b=prepare(p,s);price=rate(p,item)['unit_cost']
 if price is None:b['unpriced_receipts'][item]=b['unpriced_receipts'].get(item,0)+qty;return
 q=price*qty;b['material_cash']+=q;b['material_spend'][item]=b['material_spend'].get(item,0)+q
def shipped(s,revenue):prepare({},s)['revenue']+=revenue
def view(p,s):
 b=prepare(p,s)
 return {**b,'balance':b['revenue']-b['material_cash']-b['labor_cash']-b['utility_cash'], 'labor_rates':[{ 'pool':k,'staffed':r['count'],'hourly_cost':r.get('hourly_cost',LABOR),'cost_basis':r.get('cost_basis',LABOR_BASIS)} for k,r in p['resources'].items() if r.get('human')], 'electricity_per_kwh':p.get('electricity_per_kwh',.12),'electricity_basis':'Scenario tariff; active machine power from worker recipe or declared shop assumption. Idle facility load excluded.', 'limitations':'Prospective cash ledger, no historical backfill. Opening inventory/WIP cost, capex, depreciation, taxes and warranty excluded. All staffed human pools paid continuously, including idle/absence. Not accounting profit.'}
