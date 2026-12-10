"""Mixed-model order book and explicit simulated cash costs; no worker designs."""
import math
import vehicle_sales
MODELS={'Car':45000,'Truck':55000,'Van':35000}
COLORS=('White','Black','Red','Blue')
def sku(model,color):return f'{model}:{color}:passed'
def enabled(p):return p.get('schema_version',1)>=2
def prepare(p,s):
 if not enabled(p):return
 if 'business' not in s:
  s['business']={'started_at':s['time'],'legacy_orders':s['orders'],'legacy_shipped':s['shipped'],'sequence':0,'open_orders':[], 'closed_orders':[], 'ordered_by_sku':{},'shipped_by_sku':{},'revenue':0.,'material_cash':0.,'labor_cash':0.,'utility_cash':0.,'order_fraction':0.,'material_spend':{},'labor_spend':{}}
 vehicle_sales.initialize(s['business'],s['time'])
 return s['business']
def order(p,s,model,color,qty,source='operator'):
 row=try_order(p,s,model,color,qty,source)
 if row is None:raise ValueError('Open order limit reached')
 return row

def try_order(p,s,model,color,qty,source):
 b=prepare(p,s)
 if not b:raise ValueError('Mixed-model worker plan is not commissioned yet')
 if model not in MODELS or color not in COLORS or type(qty)!=int or not 1<=qty<=10000:raise ValueError('Invalid model, color or quantity')
 key=sku(model,color)
 immediate=len(b['open_orders'])>=500
 if immediate:
  # The limit applies to outstanding promises. A buyer taking unallocated,
  # released inventory from the yard never occupies a backlog slot.
  stock=s.get('stock',{}).get('outbound',{})
  ready=s.get('ready',{}).get('outbound',{})
  gated=any(r['node']=='outbound' for r in p.get('network',{}).get('recipes',[]))
  on_hand=min(stock.get(key,0),ready.get(key,0)) if gated else stock.get(key,0)
  if on_hand < qty or on_hand - sum(r['remaining'] for r in b['open_orders'] if r['sku']==key) < qty:
   return None
 b['sequence']+=1
 row={'id':b['sequence'],'model':model,'color':color,'sku':key,'quantity':qty,'remaining':qty,'shipped':0,'created':s['time'],'due':s['time']+vehicle_sales.PROMISE_DAYS*vehicle_sales.DAY,'unit_price':MODELS[model],'source':source}
 b['ordered_by_sku'][key]=b['ordered_by_sku'].get(key,0)+qty;s['orders']+=qty
 if immediate:
  vehicle_sales.record(s,b,stock,ready,gated,row,qty,'customer',row['unit_price'])
  row.update(status='fulfilled',remaining=0,shipped=qty,last_shipped_at=s['time'])
  b['sales']['on_time_units']+=qty
  b['closed_orders']=(b['closed_orders']+[row])[-100:]
 else:
  b['open_orders'].append(row)
  vehicle_sales.booked(b['sales'],row)
 return row

def tick(p,s,season):
 b=prepare(p,s)
 if not b:return
 arrival=p['orders_per_shift']*s['controls']['demand']/100*season/28800
 if s.get('enterprise_version'):
  sales=b['sales']
  if 'lead_sequence' not in sales:
   # Before customer-level intake, a full book accumulated demand fractions.
   # Whole arrivals here had no accepted order, identity or delivery promise.
   unbooked=int(b['order_fraction'])
   b['order_fraction']-=unbooked
   sales.update(lead_sequence=b['sequence']+unbooked,unaccepted_leads=unbooked,
                opening_unbooked_leads=unbooked,accepted_retail_leads=0)
  b['order_fraction']+=arrival
  leads=int(b['order_fraction'])
  b['order_fraction']-=leads
  accepted=0
  for i in range(leads):
   k=sales['lead_sequence']+i
   if try_order(p,s,list(MODELS)[k%3],COLORS[(k//3)%4],1,'generated') is not None:
    accepted+=1
  sales['lead_sequence']+=leads
  sales['accepted_retail_leads']+=accepted
  sales['unaccepted_leads']+=leads-accepted
 else:
  b['order_fraction']+=arrival
  qty=min(10000,int(b['order_fraction']))
  if qty and len(b['open_orders'])<500:
   k=b['sequence'];order(p,s,list(MODELS)[k%3],COLORS[(k//3)%4],qty,'generated');b['order_fraction']-=qty
 for name,r in p['resources'].items():
  if r.get('human') and not s.get('enterprise_version'):
   # Paid staffed pool, including idle time and paid absence; no fictitious free labor.
   cost=r['count']*r['hourly_cost']/3600;b['labor_cash']+=cost;b['labor_spend'][name]=b['labor_spend'].get(name,0)+cost
 for j in s['jobs'].values():b['utility_cash']+=j.get('power_kw',0)*p.get('electricity_per_kwh',.12)/3600

def received(p,s,item,qty):
 b=prepare(p,s)
 if b:
  cost=qty*p['raw_materials'][item]['unit_cost'];b['material_cash']+=cost;b['material_spend'][item]=b['material_spend'].get(item,0)+cost

def dispatch(p,s,stock,ready,has_recipe):
 b=prepare(p,s)
 if not b:return
 vehicle_sales.dispatch(p,s,stock,ready,has_recipe,MODELS,COLORS)

def validate_costs(p):
 if not enabled(p):return
 if type(p.get('dealer_stock_sales', True)) is not bool:raise ValueError('dealer_stock_sales must be a boolean')
 def finite_positive(x):return type(x) in (int,float) and math.isfinite(x) and x>0
 for key,r in p['raw_materials'].items():
  if not finite_positive(r.get('unit_cost')) or not r.get('unit') or not r.get('price_basis'):raise ValueError('Material unit, unit_cost and price_basis required: '+key)
 for key,r in p['resources'].items():
  if r.get('human') and (not finite_positive(r.get('hourly_cost')) or not r.get('cost_basis')):raise ValueError('Human hourly_cost and cost_basis required: '+key)
 if p.get('electricity_per_kwh',.12)<0:raise ValueError('Invalid electricity tariff')
