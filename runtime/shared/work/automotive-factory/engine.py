"""Deterministic CPU automotive material-flow simulation; all designs supplied by worker."""
import json, hashlib, math, sys
from pathlib import Path
from layout_rules import validate
from product_rules import validate_product
import business
import costs
import enterprise
import vehicle_sales
import factory_market
import station_capital
import conveyors
import treasury
import workforce
import production_schedule
from vehicle_rules import validate_vehicles

# Capture provenance when this process loads its simulation modules. A later
# atomic source-file swap must not relabel a still-running old interpreter.
_LOADED_SIMULATION_SOURCES = {
    'engine.py': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    'business.py': hashlib.sha256(Path(business.__file__).read_bytes()).hexdigest(),
    'production_schedule.py': hashlib.sha256(Path(production_schedule.__file__).read_bytes()).hexdigest(),
}

def simulation_sources():
    return dict(_LOADED_SIMULATION_SOURCES)

SHOPS={'receiving','blanking','stamping','body_weld','paint','trim','chassis','marriage','final_assembly','test','shipping'}
def digest(v): return hashlib.sha256(json.dumps(v,sort_keys=True).encode()).hexdigest()[:12]
def load_plan(folder):
    p=json.loads((folder/'automotive-plan.json').read_text(encoding='utf-8-sig'))
    return validate_plan(p)

def validate_plan(p):
    g=p['network']; spatial=validate(p['floor'],g)
    if not SHOPS <= {n.get('shop') for n in g['nodes']}: raise ValueError('Missing required automotive shops')
    wait = p.get('aisle_priority_wait_s')
    if wait is not None and (type(wait) is not int or not 15 <= wait <= 3600):
        raise ValueError('aisle_priority_wait_s must be an integer from 15 to 3600 simulated seconds')
    ids={n['id'] for n in g['nodes']}
    if not {'recv_raw','outbound'}<=ids: raise ValueError('Receiving/shipping identities required')
    raw=p['raw_materials']
    if not raw or any(not isinstance(v,dict) for v in raw.values()): raise ValueError('Raw supply policy required')
    def pos(v):return type(v) in (int,float) and math.isfinite(v) and v>0
    for n in g['nodes']:
        n['x'],n['y']=spatial['centers_m'][n['id']]
        if type(n.get('buffer'))!=int or not 1<=n['buffer']<=10000: raise ValueError('Finite buffer 1..10000 required')
    for item,r in raw.items():
        for k in ['per_shift','lead_s','target','reorder']:
            if type(r.get(k))!=int or r[k]<0: raise ValueError('Integer supply policy needed '+item)
        if r['target']<=r['reorder']:raise ValueError('Supply target must exceed reorder')
    pull=p.get('pull_batches',1)
    def valid_batch(value):
        return type(value) is int and 1<=value<=1000
    materials=set(raw)
    for recipe in g['recipes']:
        materials.update(recipe['input'])
    if isinstance(pull,dict):
        if not pull or any(item not in materials or not valid_batch(amount) for item,amount in pull.items()):
            raise ValueError('Per-item pull_batches requires known material IDs and integer batch counts 1..1000')
    elif not valid_batch(pull):
        raise ValueError('pull_batches must be 1..1000 or an item-to-batch-count mapping')
    for n in g['nodes']:
        limits=n.get('input_limits',{})
        if not isinstance(limits,dict) or any(not isinstance(item,str) or type(v) is not int or not 1<=v<=n['buffer'] for item,v in limits.items()):
            raise ValueError('Station input_limits must map items to integer unit caps within buffer capacity')
    recipes=g['recipes']
    if not business.enabled(p) and len({r['node'] for r in recipes})!=len(recipes):raise ValueError('One recipe per station for legacy plans')
    if business.enabled(p) and (any(not r.get('id') for r in recipes) or len({r['id'] for r in recipes})!=len(recipes)):raise ValueError('Every mixed-model recipe requires a unique id')
    for r in recipes:
        if r['node'] not in ids or not pos(r.get('time_s')) or not r.get('cycle_basis'):raise ValueError('Recipe duration and assumption provenance required')
        for k in ['input','output']:
            if not r.get(k) or any(type(q)!=int or q<1 for q in r[k].values()):raise ValueError(f"Station {r['node']} {k} requires positive INTEGER part counts, got {r.get(k)}; use failure_probability for stochastic quality loss, not fractional parts")
        if not 0<=r.get('failure_probability',0)<=1:raise ValueError('Invalid quality probability')
        for pool,q in r.get('resources',{}).items():
            if pool not in p['resources'] or type(q)!=int or q<1 or q>p['resources'][pool]['count']:raise ValueError('Invalid shared resource')
    if not business.enabled(p):
        if not any(r['output'].get('car_passed') and r['node'] in {n['id'] for n in g['nodes'] if n['shop']=='test'} for r in recipes):raise ValueError('Test must produce car_passed')
        if any(r['output'].get('car_passed',0)>r['input'].get('car_passed',0) and next(n['shop'] for n in g['nodes'] if n['id']==r['node'])!='test' for r in recipes):raise ValueError('Only test may create newly passed cars')
    if any(r['output'].get(i,0)>r['input'].get(i,0) for r in recipes for i in raw):raise ValueError('Recipes cannot create purchased raw material')
    if not 1<=p['orders_per_shift']<=10000:raise ValueError('Invalid demand')
    for r in recipes:
        for k in ('setup_s','changeover_s','power_kw'):
            v=r.get(k,0)
            if type(v) not in (int,float) or not math.isfinite(v) or v<0:raise ValueError('Invalid '+k)
    business.validate_costs(p)
    if business.enabled(p):
        treasury.validate_actions(p)
        workforce.validate(p)
        production_schedule.policy(p)
    if business.enabled(p):
        from product_rules import validate_battery
        validate_battery(p);validate_vehicles(p)
    else:validate_product(p)
    conveyors.validate(p)
    return p

def initial(p):
    return dict(time=0,layout=digest(p),orders=0,shipped=0,stock={n['id']:{} for n in p['network']['nodes']},jobs={},transit=[],ready={},cycles={},received={},consumed={},produced={},scrapped={},recentJobs=[],recentTrips=[],closedPO=[],openPO=[],sequence=0,controls={'demand':100,'material':next(iter(p['raw_materials'])),'supply':100,'absence':0},revision=0,orderFraction=0,lastEdit=None,seed=20261106)

def sample(s,key):
    return int(hashlib.sha256((str(s['seed'])+':'+str(key)).encode()).hexdigest()[:12],16)/16**12

def route_conflicts(cells,start,duration,transit):
    """Conservative timed cell reservations, including one-cell vehicle clearance.
    Five seconds loading; remaining duration follows physical route length/speed.
    No whole-route lock: following vehicles can use cleared sections.
    """
    def windows(path,t,end):
        step=max(.001,(end-t-5)/max(1,len(path)));result={}
        for i,c in enumerate(path):
            result.setdefault(tuple(c),[]).append((t if i==0 else t+5+(i-1)*step,t+5+(i+2)*step))
        return result
    proposed=windows(cells,start,start+duration)
    for trip in transit:
        occupied=windows(trip['cells'],trip['t'],trip['end_t'])
        for cell in proposed.keys() & occupied.keys():
            if any(a<d and c<b for a,b in proposed[cell] for c,d in occupied[cell]):return True
    return False

def wip_compatible_install(old,new,state):
    """Allow additive transport/policy edits without destroying or teleporting WIP.

    An occupied factory need not empty unchanged belts to install a new belt.
    Keep all recipes, resources, station positions and occupied lanes unchanged.
    Node bin/admission changes may increase capacity or restrict future arrivals,
    but may never reduce a buffer below its prior limit. Geometry edits still drain.
    """
    for key,resource in old.get('resources',{}).items():
        other=new.get('resources',{}).get(key)
        if not other or other.get('count',0)<resource.get('count',0):return False
        if {k:v for k,v in resource.items() if k!='count'} != {k:v for k,v in other.items() if k!='count'}:return False
    old_recipes={r['id']:r for r in old['network']['recipes']};new_recipes={r['id']:r for r in new['network']['recipes']}
    if any(new_recipes.get(k)!=v for k,v in old_recipes.items()):return False
    before={n['id']:n for n in old['network']['nodes']}
    after={n['id']:n for n in new['network']['nodes']}
    if not set(before)<=set(after):return False
    for key,node in before.items():
        other=after[key]
        if other.get('buffer',0)<node.get('buffer',0):return False
        if {k:v for k,v in node.items() if k not in ('buffer','input_limits','x','y')} != {k:v for k,v in other.items() if k not in ('buffer','input_limits','x','y')}:return False
    if {k:v for k,v in old['floor'].items() if k not in ('routes','tiles','aisles','buildings')} != {k:v for k,v in new['floor'].items() if k not in ('routes','tiles','aisles','buildings')}:return False
    before={t['id']:t for t in old['floor']['tiles']};after={t['id']:t for t in new['floor']['tiles']}
    if not set(before)<=set(after):return False
    for key,tile in before.items():
        other=after[key]
        # A paid expansion may wrap existing floor area, but cannot move it or
        # consume any cell occupied by a saved transport path.
        if {k:v for k,v in tile.items() if k not in ('ports','x','y','w','h')} != {k:v for k,v in other.items() if k not in ('ports','x','y','w','h')}:return False
        if tile.get('rotation',0) or other.get('rotation',0):
            if any(tile[k]!=other[k] for k in ('x','y','w','h')):return False
        if not (other['x']<=tile['x'] and other['y']<=tile['y'] and other['x']+other['w']>=tile['x']+tile['w'] and other['y']+other['h']>=tile['y']+tile['h']):return False
        for trip in state.get('transit',[]):
            for x,y in trip.get('cells',[]):
                if other['x']<=x<other['x']+other['w'] and other['y']<=y<other['y']+other['h'] and not (tile['x']<=x<tile['x']+tile['w'] and tile['y']<=y<tile['y']+tile['h']):return False
        removed_ports=set(map(tuple,tile.get('ports',[])))-set(map(tuple,other.get('ports',[])))
        for trip in state.get('transit',[]):
            cells=trip.get('cells',[])
            if cells and ((trip.get('from')==key and tuple(cells[0]) in removed_ports) or (trip.get('to')==key and tuple(cells[-1]) in removed_ports)):return False
    occupied_paths={tuple(c) for trip in state.get('transit',[]) for c in trip.get('cells',[])}
    for key in set(after)-set(before):
        t=after[key]
        if any(t['x']<=x<t['x']+t['w'] and t['y']<=y<t['y']+t['h'] for x,y in occupied_paths):return False
    old_belts={b['id']:b for b in old.get('conveyors',[])};new_belts={b['id']:b for b in new.get('conveyors',[])}
    for trip in state.get('transit',[]):
        lane=trip.get('conveyor')
        if lane and (lane not in old_belts or new_belts.get(lane)!=old_belts[lane]):return False
        # Stored trip paths/times stay untouched; new routing affects future trips only.
        if trip['from'] not in after or trip['to'] not in after:return False
    return True

def advance(p,s,seconds=6, start_new=True):
    g=p['network'];nodes={n['id']:n for n in g['nodes']};recipes={r['node']:r for r in g['recipes']}
    business.prepare(p,s)
    costs.prepare(p,s)
    routes={(r['from'],r['to'],r['item']):r for r in p['floor']['routes']}
    def stock(n):return s['stock'].setdefault(n,{})
    def add(n,i,q):stock(n)[i]=stock(n).get(i,0)+q
    company=bool(s.get('enterprise_version'))
    limits={n:row['buffer'] for n,row in nodes.items()}
    if company:
        schedule=workforce.compile_schedule(p)
        physical=station_capital.storage_limits(p,s['storage_anchor'])
        limits={n:min(size,physical[n]) for n,size in limits.items()}
    def room(n):return limits[n]-sum(stock(n).values())-sum(t['qty'] for t in s['transit'] if t['to']==n and not t.get('point_of_use'))-sum(s['jobs'].get(n,{}).get('output',{}).values())
    outputs_by_node = {}
    for recipe in g['recipes']:
        outputs_by_node.setdefault(recipe['node'], set()).update(recipe['output'])

    # Worker-controlled kanban policy. Reserve inbound stock per material so one
    # abundant component cannot occupy the entire assembly supermarket.
    delivery_limits = {}
    pull=p.get('pull_batches')
    if pull:
        for recipe in g['recipes']:
            for item,qty in recipe['input'].items():
                key=(recipe['node'],item)
                batches=pull.get(item) if isinstance(pull,dict) else pull
                if batches:
                    delivery_limits[key]=max(delivery_limits.get(key,0),qty*batches)
    for n in nodes.values():
        for item,limit in n.get('input_limits',{}).items():
            key=(n['id'],item)
            # An explicit material order quantity and a physical bin limit
            # both constrain admission. Scalar batch defaults can be overridden.
            delivery_limits[key]=min(delivery_limits.get(key,limit),limit) if isinstance(pull,dict) else limit

    belt_edges={}
    for lane in p.get('conveyors',[]):
        for item in lane['items']:belt_edges.setdefault((lane['from'],lane['to'],item),[]).append(lane)
    recipes_by_id = {r.get('id'): r for r in g['recipes']}
    kit_recipes={n:[r for r in g['recipes'] if r['node']==n and len(r['input'])>1] for n in nodes}
    kit_input_items={n:{item for recipe in rows for item in recipe['input']} for n,rows in kit_recipes.items()}
    max_input_batch={}
    for recipe in g['recipes']:
        for item,qty in recipe['input'].items():max_input_batch[item]=max(max_input_batch.get(item,0),qty)
    outage_cache={}
    kit_sources={}
    for edge in g['edges']:kit_sources.setdefault((edge['to'],edge['item']),set()).add(edge['from'])
    downstream_kits={}
    for edge in g['edges']:
        for recipe in kit_recipes[edge['to']]:
            if edge['item'] in recipe['input']:downstream_kits.setdefault((edge['from'],edge['item']),[]).append(recipe)
    kit_choice={}
    kit_allocations={}
    pre_keys, admission_keys = production_schedule.pre_marriage_demand(p) if company else ([], {})
    recipe_keys = {id(r): keys for r, keys in zip(g['recipes'], pre_keys)}
    def current_slots():
        if 'slots' not in kit_allocations:
            kit_allocations['slots']=production_schedule.allocations(p,s)
        return kit_allocations['slots']
    def has_demand(keys):
        return not keys or any(current_slots()[key]['free'] > 0 for key in keys)
    def recipe_eligible(r):
        if not company:return True
        if not has_demand(recipe_keys.get(id(r),())):return False
        if r.get('process_stage')=='marriage':
            return current_slots()[production_schedule.job_key(r)]['free']>=sum(r['output'].values())
        return True
    def admission_eligible(node,item):
        return not company or has_demand(admission_keys.get((node,item),()))
    def delivery_room(node,item):
        if not admission_eligible(node,item):return 0
        free=room(node)
        # Assemble one compatible vehicle kit at a time. Per-item caps alone
        # allow different model/color parts to fill every slot without a full kit.
        if item in kit_input_items[node]:
            kits=kit_recipes[node]
            if company:
                # A complete speculative kit is not eligible when its finished
                # stock target is already covered. Selecting it would block all
                # customer variants forever, despite spare floor capacity.
                cache_key=('eligible',node)
                if cache_key not in kit_allocations:
                    kit_allocations[cache_key]=[r for r in kits if recipe_eligible(r)]
                kits=kit_allocations[cache_key]
                if not kits:return 0
            incoming={}
            for trip in s['transit']:
                if trip['to']==node:incoming[trip['item']]=incoming.get(trip['item'],0)+trip['qty']
            def score(r):
                own=sum(min(q,max(0,input_available(r,i))+incoming.get(i,0)) for i,q in r['input'].items())
                # One required component cannot earn credit twice merely because
                # another copy is held in a peer bin. Count combined coverage
                # once per ingredient before comparing compatible vehicle kits.
                coverage=sum(min(q,max(0,input_available(r,i))+incoming.get(i,0)+sum(min(stock(src).get(i,0),s['ready'].get(src,{}).get(i,0)) if release_required(src,i) else stock(src).get(i,0) for src in kit_sources.get((node,i),()))) for i,q in r['input'].items())
                partners=sum(sum(min(q,max(0,input_available(dr,i))) for i,q in dr['input'].items() if i not in r['output']) for out in r['output'] for dr in downstream_kits.get((node,out),[]) if recipe_eligible(dr))
                return coverage,partners,own
            if kits:
                selected=kit_choice.get(node)
                if selected is None:
                    held_recipe = next((trip['point_of_use'] for trip in s['transit']
                                        if trip['to']==node and trip.get('point_of_use')), None)
                    selected = next((r for r in kits if r['id']==held_recipe), None) or max(kits,key=score)
                    kit_choice[node] = selected
                needed=selected['input'].get(item,0)-max(0,input_available(selected,item))-incoming.get(item,0)
                free=min(free,max(0,needed))
        cap=delivery_limits.get((node,item))
        if cap is None:return free
        reserved=sum(t['qty'] for t in s['transit'] if t['to']==node and t['item']==item)
        returning=s['jobs'].get(node,{}).get('output',{}).get(item,0)
        return min(free,cap-stock(node).get(item,0)-reserved-returning)

    def direct_kit_need(node, item):
        # An inherited bin can be physically full of one kit component. Deliver
        # missing partners on the ordinary carriers and consume them at the
        # fixture. The carriers remain occupied until assembly actually starts.
        if not company or nodes[node].get('shop') != 'chassis' or item not in kit_input_items[node] or not admission_eligible(node,item):
            return 0
        held = [e for e in s['transit'] if e['to']==node and e.get('point_of_use')]
        recipe = kit_choice.get(node)
        if not recipe or item not in recipe['input']:
            return 0
        if held and any(e['point_of_use'] != recipe['id'] for e in held):
            return 0
        if not held and not any(stock(node).get(i, 0) > q for i,q in recipe['input'].items()):
            return 0
        inbound = {}
        for trip in s['transit']:
            if trip['to']==node:
                inbound[trip['item']] = inbound.get(trip['item'],0) + trip['qty']
        missing = {i:max(0,q-input_available(recipe,i)-inbound.get(i,0))
                   for i,q in recipe['input'].items()}
        if not held and sum(missing.values()) <= max(0,room(node)):
            return 0
        trips = sum(math.ceil(q/p.get('carrier_batch',4)) for q in missing.values())
        if len(held)+trips > p.get('transporters',4):
            return 0
        # Start a direct kit only if every missing partner is available on a
        # declared route. A carrier cannot recover space by waiting indefinitely
        # for an input which the current line cannot supply.
        for i,q in missing.items():
            sources = kit_sources.get((node,i),())
            if q and sum(min(stock(src).get(i,0),s['ready'].get(src,{}).get(i,0))
                         if release_required(src,i) else stock(src).get(i,0)
                         for src in sources if (src,node,i) not in belt_edges) < q:
                return 0
        return max(0, min(missing[item],delivery_limits.get((node,item),math.inf)
                          -stock(node).get(item,0)-inbound.get(item,0)))

    def release_required(node, item):
        # Mixed-use stations handle both through freight and their own output.
        # Same-item inspections still release stock only after their cycle finishes.
        if business.enabled(p):
            return item in outputs_by_node.get(node, set())
        return node in recipes

    def input_available(recipe, item):
        node = recipe['node']
        on_hand = stock(node).get(item, 0)
        if business.enabled(p) and item not in recipe['output']:
            return on_hand
        return on_hand - s['ready'].get(node, {}).get(item, 0)

    # A recipe reserves complete crews. Jobs persisted by previous releases use
    # the same units and keep their reservations until the operation finishes.
    attendance = 1 - s['controls']['absence'] / 100
    resource_capacity = {
        name: workforce.available_crews(p, name, attendance) if spec.get('human') else spec['count']
        for name, spec in p['resources'].items()
    }
    if company:
        job_keys=[production_schedule.job_key(r) for r in g['recipes']]
    for step in range(seconds):
        kit_choice.clear()
        kit_allocations.clear()
        s['time']+=1;t=s['time'];c=s['controls'];costs.tick(p,s)
        season=1+.25*math.sin(2*math.pi*t/(28800*90))
        if company:
            season=factory_market.update(s,p)['multiplier']
            workforce.tick(s,schedule)
            cash_left=treasury.spendable(s)
        # During a layout drain, finish consuming accumulated loads without feeding belts.
        draining_belts=not start_new and any(x.get('conveyor') for x in s['transit'])
        draining_carriers=not start_new and any(e.get('point_of_use') for e in s['transit'])
        can_start=(start_new or draining_belts or draining_carriers) and (not company or treasury.operating(s))
        if business.enabled(p):
            previous_revenue=s['business']['revenue']
            business.tick(p,s,season)
        else:
            s['orderFraction']+=p['orders_per_shift']*c['demand']/100*season/28800
            q=int(s['orderFraction']);s['orders']+=q;s['orderFraction']-=q
        # Exogenous, repeatable disruptions independent of candidate geometry.
        day=t//28800; disrupted=list(p['raw_materials'])[day%len(p['raw_materials'])] if day%7==3 else None
        for item,r in p['raw_materials'].items():
            onhand=sum(v.get(item,0) for v in s['stock'].values())+sum(e['qty'] for e in s['transit'] if e['item']==item)
            pending=sum(e['remaining'] for e in s['openPO'] if e['item']==item)
            if t%300==1 and onhand+pending<=r['reorder']:
                s['sequence']+=1;s['openPO'].append(dict(id=s['sequence'],item=item,qty=r['target']-onhand-pending,remaining=r['target']-onhand-pending,due=t+r['lead_s']))
            rate=r['per_shift']*(c['supply']/100 if item==c['material'] else 1)*(.4 if item==disrupted else 1)
            due_units=int(t*rate/28800)-int((t-1)*rate/28800)
            if due_units>0:
                dock_space=delivery_room('recv_raw',item)
                if company:
                    dock_space=min(dock_space,int(cash_left/r['unit_cost']))
                if dock_space<1:continue
                po=next((e for e in s['openPO'] if e['item']==item and e['due']<=t and e['remaining']>0),None)
                if po:
                    delivered=min(due_units,po['remaining'],int(dock_space))
                    if company:cash_left-=delivered*r['unit_cost']
                    add('recv_raw',item,delivered);po['remaining']-=delivered;s['received'][item]=s['received'].get(item,0)+delivered;business.received(p,s,item,delivered);costs.received(p,s,item,delivered)
        done=[e for e in s['openPO'] if e['remaining']==0];s['closedPO']=(s['closedPO']+done)[-50:];s['openPO']=[e for e in s['openPO'] if e['remaining']>0]
        def belt_free(n,i):
            carrier_reserved=sum(e['qty'] for e in s['transit'] if e['to']==n and not e.get('conveyor'))
            production=sum(s['jobs'].get(n,{}).get('output',{}).values())
            free=limits[n]-sum(stock(n).values())-carrier_reserved-production
            cap=delivery_limits.get((n,i))
            return min(free,cap-stock(n).get(i,0)) if cap is not None else free
        conveyors.advance(p,s,t,add,belt_free)
        for e in list(s['transit']):
            if not e.get('conveyor') and not e.get('point_of_use') and e['end_t']<=t:add(e['to'],e['item'],e['qty']);s['transit'].remove(e);s['recentTrips'].append(e)
        for n,j in list(s['jobs'].items()):
            if j['end_t']<=t:
                failed=sample(s,(n,s['cycles'][n],'quality'))<j.get('failure_probability',recipes[n].get('failure_probability',0))
                for i,q in j['output'].items():
                    if failed:s['scrapped'][i]=s['scrapped'].get(i,0)+q
                    else:add(n,i,q);s['ready'].setdefault(n,{})[i]=s['ready'].get(n,{}).get(i,0)+q
                    s['produced'][i]=s['produced'].get(i,0)+q
                if business.enabled(p) and not failed and j.get('process_stage') in ('end_of_line_test','final_inspection'):
                    model,color=j.get('vehicle_model'),j.get('paint_color')
                    if model in business.MODELS and color in business.COLORS:
                        sku=business.sku(model,color)
                        s.setdefault('quality_history',{}).setdefault(sku,{})[j['process_stage']]=dict(at=t,station=n,recipe=j['recipe_id'])
                s['recentJobs'].append(j);del s['jobs'][n]
        # Reserve timed cell occupancy; conflicting trajectories queue.
        transporters=p.get('transporters',4)
        # Oldest eligible request first, with rotating ties. Preserve waiting age
        # while shared aisles are occupied, rather than rewarding JSON edge order.
        edges=g['edges']; cursor=s.get('dispatchCursor',0)%max(1,len(edges))
        waiting=s.setdefault('dispatchWaiting',{});queue=[]
        for offset in (range(len(edges)) if can_start else []):
            j=(cursor+offset)%len(edges);e=edges[j]
            a,b,i=e['from'],e['to'],e['item'];key='|'.join((a,b,i))
            available=min(stock(a).get(i,0),s['ready'].get(a,{}).get(i,0)) if release_required(a,i) else stock(a).get(i,0)
            lanes=belt_edges.get((a,b,i))
            if lanes:
                waiting.pop(key,None)
                if not start_new:continue
                if not admission_eligible(b,i):continue
                lane_cursor=s.setdefault('conveyorDispatchCursor',{}).get(key,0)%len(lanes)
                for offset in range(len(lanes)):
                    lane_index=(lane_cursor+offset)%len(lanes);belt=lanes[lane_index]
                    available=min(stock(a).get(i,0),s['ready'].get(a,{}).get(i,0)) if release_required(a,i) else stock(a).get(i,0)
                    reserved=sum(x['qty'] for x in s['transit'] if x['to']==b and x['item']==i)
                    demand=delivery_limits.get((b,i),limits[b])-stock(b).get(i,0)-reserved
                    if any(r.get('process_stage') in ('marriage','chassis_assembly') and i in r['input'] for r in kit_recipes[b]):
                        # Belts and carriers must feed the same eligible kit.
                        # Resolve eligibility without reserving all belt loads as
                        # dock slots: blocked lanes still accumulate physically.
                        delivery_room(b,i)
                        selected=kit_choice.get(b)
                        if selected is None:continue
                        demand=min(demand,selected['input'].get(i,0)-stock(b).get(i,0)-reserved)
                    def release(n,item):
                        if release_required(n,item):s['ready'][n][item]-=1
                    if conveyors.admit(p,s,belt,e,t,available,demand,add,release):
                        s['dispatchCursor']=(j+1)%len(edges)
                        s['conveyorDispatchCursor'][key]=(lane_index+1)%len(lanes)
                continue
            if available < 1:
                waiting.pop(key,None);continue
            space = delivery_room(b,i)
            if space < 1 and direct_kit_need(b,i) < 1:
                waiting.pop(key,None);continue
            waiting.setdefault(key,t);queue.append((waiting[key],(j-cursor)%len(edges),j,e,key))
        protected_lane = None
        max_wait = p.get('aisle_priority_wait_s')
        for eligible_since,__,edge_index,e,key in sorted(queue):
            carriers=[x for x in s['transit'] if not x.get('conveyor')]
            if len(carriers)>=transporters:break
            a,b,i=e['from'],e['to'],e['item'];route=routes[a,b,i];cells=route['cells']
            duration=5+len(cells)*p['floor']['tile_m']/p.get('carrier_speed_m_s',1)
            if protected_lane is not None:
                # Hold one carrier and the disputed aisle for the oldest delayed trip.
                if len(carriers) >= transporters-1 or any(tuple(c) in protected_lane for c in cells):
                    continue
            if route_conflicts(cells,t,duration,carriers):
                if max_wait and t-eligible_since >= max_wait and protected_lane is None:
                    protected_lane = set(map(tuple,cells))
                continue
            available=min(stock(a).get(i,0),s['ready'].get(a,{}).get(i,0)) if release_required(a,i) else stock(a).get(i,0)
            space = delivery_room(b,i)
            direct_space = direct_kit_need(b,i) if space < 1 else 0
            if direct_space:space = direct_space
            q=min(int(available),int(space),int(p.get('carrier_batch',4)))
            if q<1:continue
            add(a,i,-q)
            if release_required(a,i):s['ready'][a][i]-=q
            duration=5+len(cells)*p['floor']['tile_m']/p.get('carrier_speed_m_s',1)
            trip=dict(e,t=t,end_t=t+duration,qty=q,cells=cells)
            if direct_space:trip['point_of_use']=kit_choice[b]['id']
            s['transit'].append(trip);s['dispatchCursor']=(edge_index+1)%len(edges);waiting.pop(key,None)
        assigned={k:sum(j.get('resources',{}).get(k,0) for j in s['jobs'].values()) for k in p['resources']}
        recipe_list=g['recipes'];recipe_cursor=s.get('recipeCursor',0)%max(1,len(recipe_list))
        candidates=[(recipe_cursor+i)%len(recipe_list) for i in range(len(recipe_list))] if can_start else []
        if business.enabled(p) and candidates:
            # Each physical station remembers when it last ran each eligible recipe.
            # Simultaneous starts elsewhere cannot reset this history. The rotating
            # cursor still breaks ties, including the first run of a new recipe.
            history=s.setdefault('recipeLastStart',{})
            def last_start(index):
                recipe=recipe_list[index]
                return history.get(recipe['node'],{}).get(recipe['id'],-1)
            candidates.sort(key=last_start)
        if company:
            if step == 0 or t % 60 == 0:
                slots=production_schedule.allocations(p,s)
            candidates.sort(key=lambda idx: production_schedule.priority(recipe_list[idx],job_keys[idx],slots,t))
        direct_by_node={}
        for trip in s['transit']:
            if trip.get('point_of_use'):direct_by_node.setdefault(trip['to'],[]).append(trip)
        for ri in candidates:
            r=recipe_list[ri];n=r['node']
            if n in s['jobs']:continue
            if not recipe_eligible(r):continue
            if len(r['input'])>1 and nodes[n].get('shop')!='chassis':
                delivery_room(n,next(iter(r['input'])))
                if kit_choice.get(n,{}).get('id')!=r.get('id'):continue
            # Backpressure at receiving and chassis: keep one downstream batch,
            # so speculative variants cannot exhaust shared floor capacity.
            if nodes[n].get('shop') in ('receiving','chassis'):
                if any(stock(n).get(i,0)-r['input'].get(i,0)+q > max(q,max_input_batch.get(i,0)) for i,q in r['output'].items()):continue
            if r.get('process_stage')=='powertrain_install':
                wanted=False
                for item in r['output']:
                    for dest in {e['to'] for e in edges if e['from']==n and e['item']==item}:
                        if dest in kit_recipes and delivery_room(dest,item)>0:wanted=True
                if not wanted:continue
            commitment=slots[job_keys[ri]] if company and job_keys[ri] and r.get('process_stage')=='marriage' else None
            build_units=sum(r['output'].values())
            if commitment is not None and commitment['free'] < build_units:continue
            # Repeatable 120s equipment outage per station/shift, explicit synthetic assumption.
            outage_key=(n,day)
            if outage_key not in outage_cache:outage_cache[outage_key]=int(sample(s,(n,day,'breakdown'))*28000)
            outage=outage_cache[outage_key]
            if outage<=t%28800<outage+120:continue
            resources=r.get('resources',{})
            if any(assigned[k]+q>resource_capacity[k] for k,q in resources.items()):continue
            direct_loads = [e for e in direct_by_node.get(n,())
                            if recipes_by_id[e['point_of_use']]['input']==r['input']]
            if direct_loads and any(e['end_t']>t for e in direct_loads):continue
            delivered = {}
            for e in direct_loads:delivered[e['item']]=delivered.get(e['item'],0)+e['qty']
            if any(input_available(r,i)+delivered.get(i,0)<q for i,q in r['input'].items()):continue
            # An inherited overfull bin may process or reduce its existing stock.
            # Only net growth requires free room; all new receipts still require admission.
            if max(0,room(n))+sum(r['input'].values())-sum(delivered.values())<sum(r['output'].values()):continue
            for e in direct_loads:
                s['transit'].remove(e)
                s['recentTrips'].append(e)
            for i,q in r['input'].items():
                add(n,i,-(q-delivered.get(i,0)))
                released = s['ready'].get(n,{})
                if i in released:released[i]=min(released[i],stock(n)[i])
                s['consumed'][i]=s['consumed'].get(i,0)+q
            cycle=s['cycles'].get(n,0);setup=r.get('setup_s',0) if cycle%max(1,r.get('setup_every',1))==0 else 0
            changeover=r.get('changeover_s',0) if s.get('lastRecipe',{}).get(n) not in (None,r.get('id',n)) else 0
            setup+=changeover
            j=dict(node=n,recipe_id=r.get('id',n),vehicle_model=r.get('vehicle_model'),paint_color=r.get('paint_color'),process_stage=r.get('process_stage'),t=t,setupUntil=t+setup,end_t=t+setup+r['time_s'],output=r['output'],resources=resources,failure_probability=r.get('failure_probability',0),power_kw=r.get('power_kw',costs.POWER.get(nodes[n].get('shop'),5)))
            if commitment is not None:
                customer_units=min(build_units,commitment['customer'])
                j['build_for']='customer' if customer_units else 'dealer_stock'
                book=s.setdefault('production_allocations',{'customer':0,'dealer_stock':0})
                book['customer']+=customer_units;book['dealer_stock']+=build_units-customer_units
                commitment['free']-=build_units;commitment['customer']-=customer_units
            s.setdefault('lastRecipe',{})[n]=r.get('id',n);s['recipeCursor']=(ri+1)%len(recipe_list)
            s['jobs'][n]=j;s['cycles'][n]=cycle+1
            if business.enabled(p):history.setdefault(n,{})[r['id']]=t
            for k,q in resources.items():assigned[k]+=q
        if business.enabled(p):
            business.dispatch(p,s,stock('outbound'),s['ready'].setdefault('outbound',{}),'outbound' in recipes)
            costs.shipped(s,s['business']['revenue']-previous_revenue)
        else:
            q=min(stock('outbound').get('car_passed',0),s['orders']-s['shipped'],s['ready'].get('outbound',{}).get('car_passed',0) if 'outbound' in recipes else math.inf);s['shipped']+=q;add('outbound','car_passed',-q);costs.shipped(s,q*business.MODELS['Car'])
            if 'outbound' in recipes:s['ready'].setdefault('outbound',{})['car_passed']=s['ready'].get('outbound',{}).get('car_passed',0)-q
        if company:treasury.settle(s)
    s['recentJobs']=[j for j in s['recentJobs'] if j['end_t']>s['time']-360]
    s['recentTrips']=[e for e in s['recentTrips'] if e['end_t']>s['time']-360]
    return s

def output(p,s,folder=None):
    import campus_draft
    try:
        vision_result = json.loads(Path(__file__).with_name('factory-vision-result.json').read_bytes())
    except (FileNotFoundError, ValueError):
        vision_result = None
    from proposal_review import review as review_proposal
    from layout_comparison import read_comparison, accepted_worker_replay
    draft=campus_draft.review(folder,p,s) if folder else None
    pending = review_proposal(folder,p,s) if folder else None
    if pending:
        pending = {**pending, 'evaluation': read_comparison(s, proposed_sha=pending['source_sha256'])}
    purchasing=[]
    for i,r in p['raw_materials'].items():
        on=sum(v.get(i,0) for v in s['stock'].values());moving=sum(e['qty'] for e in s['transit'] if e['item']==i)
        purchasing.append(dict(**costs.rate(p,i),item=i,onHand=on,moving=moving,ordered=sum(e['remaining'] for e in s['openPO'] if e['item']==i),received=s['received'].get(i,0),used=s['consumed'].get(i,0)-s['produced'].get(i,0)+s['scrapped'].get(i,0),opening=0,supplyPerShift=r['per_shift'],reorder=r['reorder'],target=r['target'],lead=r['lead_s'],balance_error=s['received'].get(i,0)+s['produced'].get(i,0)-s['scrapped'].get(i,0)-s['consumed'].get(i,0)-on-moving))
    if s['controls']['material'] not in p['raw_materials']:s['controls']['material']=next(iter(p['raw_materials']))
    u=dict(demand_percent=s['controls']['demand'],base_orders_per_shift=p['orders_per_shift'],target_orders_per_shift_before_seasonality=p['orders_per_shift']*s['controls']['demand']/100,material=s['controls']['material'],supply_percent=s['controls']['supply'],scheduled_material_units_per_shift_after_scaling=p['raw_materials'][s['controls']['material']]['per_shift']*s['controls']['supply']/100,absence_percent=s['controls']['absence'])
    company_view={}
    if s.get('enterprise_version'):
        company_view={'acceptedPolicy':{k:v for k,v in p.items() if k not in ('network','floor')},'factoryFinance':treasury.view(s),'staffing':workforce.view(p,s),
                      'stationPrices':station_capital.catalog(),'physicalBufferLimits':station_capital.storage_limits(p,s['storage_anchor'])}
    economics=costs.view(p,s)
    if 'staffing' in company_view:
        economics.update(labor_rates=company_view['staffing']['labor_rates'],
                         limitations='Operating totals span the recorded plant. Company treasury starts at enterprise commissioning; payroll now follows the staffed shift schedule.')
    if s.get('business'):
        company_view['vehicleSales']=vehicle_sales.view(s)
    capacity_replay=accepted_worker_replay(s,folder)
    return dict({k:v for k,v in s.items() if k not in ('plan','_campus_review','_proposal_review','_accepted_capacity_replay')},**company_view,simulation_sources=simulation_sources(),accepted_plan_json=json.dumps(p,separators=(",",":"),allow_nan=False),acceptedCapacityReplay=capacity_replay,pendingExperiment=pending,previousExperiment=None if pending and pending.get('evaluation') else read_comparison(s,last_trial=True),layoutComparison=read_comparison(s),factory_vision_result=vision_result,campusDraft=draft,network=p['network'],floor=p['floor'],conveyors=conveyors.view(p,s),conveyorCatalog=conveyors.CATALOG,jobs=list(s['jobs'].values()),operatingUnits=u,purchasing=purchasing,speed=6,placed=len(p['floor']['tiles']),requestLayout=s['layout'],resources=p['resources'],schema_version=p.get('schema_version',1),catalog={'models':business.MODELS,'colors':business.COLORS},economics=economics)

def main():
    request=json.load(sys.stdin);folder=Path(request['folder']);state=request.get('state')
    if request.get('operation')=='customer_order':
        if not state or request.get('revision')!=state['revision']:raise ValueError('Revision changed')
        p=state['plan'];previous_revenue=state['business']['revenue'];row=business.order(p,state,request['model'],request['color'],request['quantity'])
        revenue=state['business']['revenue']-previous_revenue
        if revenue:
            costs.shipped(state,revenue)
            if state.get('enterprise_version'):treasury.settle(state)
        state['revision']+=1
        return print(json.dumps({'state':state,'view':output(p,state,folder),'order':row}))
    try:
        p=load_plan(folder)
        reference = (state or {}).get('operator_reference')
        if reference and p.get('reference_provenance', {}).get('version') != reference['version']:
            raise ValueError('Stale pre-reference proposal. Start from the current accepted_plan_json; preserve reference provenance while editing your own candidate.')
        # Commission an exact published campus against its intended plant. A
        # subsequent native floor revision always supersedes the prior release.
        release_path=Path(__file__).with_name('commissioned-campus.json')
        if state and release_path.is_file() and not p['floor'].get('buildings'):
            release=json.loads(release_path.read_bytes())
            prior=state.get('plan',{}).get('campus_release',{})
            after=release['release_after']
            current_run=prior.get('artifact_id')==release['artifact_id'] or any(
                all(receipt.get(k)==v for k,v in after.items())
                for receipt in state.get('business',{}).get('recent_shipments',[]))
            geometry={k:v for k,v in p['floor'].items() if k!='routes'}
            if current_run and release['base_geometry']==digest(geometry):
                import base64
                from campus_draft import _router
                source=base64.b64decode(release['source_b64'],validate=True)
                if hashlib.sha256(source).hexdigest()!=release['source_sha256']:
                    raise ValueError('Commissioned campus source checksum mismatch')
                _router.apply_campus(p,json.loads(source.decode('utf-8-sig')))
                validate_plan(p)
                p['campus_release']={k:release[k] for k in ('worker','source','source_sha256','artifact_id')}
        if request.get('paused') and state and state.get('plan'):
            p=state['plan']
    except (ValueError,KeyError,TypeError,OSError) as exc:
        if not state or not state.get('plan'):raise
        p=state['plan']
        if not request.get('paused'):advance(p,state,request.get('seconds',6))
        return print(json.dumps({'state':state,'view':output(p,state,folder),'held':'Candidate rejected; prior valid floor continues: '+str(exc)}))
    if state and business.enabled(state.get('plan',{})) and not state.get('enterprise_version') and not request.get('paused'):
        enterprise.enable(state['plan'],state,enterprise.opening_basis(state))
    sig=digest(p)
    if not state:
        state=initial(p);state['plan']=p
        if business.enabled(p):enterprise.enable(p,state,founding=True)
    elif state['layout']!=sig:
        ids={n['id'] for n in p['network']['nodes']}
        removed={n:{i:q for i,q in v.items() if q} for n,v in state['stock'].items() if n not in ids and sum(v.values())}
        if removed:
            old=state['plan']
            if not request.get('paused'):advance(old,state,request.get('seconds',6))
            return print(json.dumps({'state':state,'view':output(old,state,folder),'held':'Candidate rejected; prior floor continues. Cannot remove stocked stations: '+json.dumps(removed)}))
        if state.get('enterprise_version'):
            try:
                quote=enterprise.quote_candidate(state,p)
                # Preview the combined credit/equity and installation transaction without booking it.
                trial={'time':state['time'],'treasury':state['treasury']}
                treasury.commission(trial,p,quote['total_usd'])
            except ValueError as exc:
                old=state['plan']
                if not request.get('paused'):advance(old,state,request.get('seconds',6))
                return print(json.dumps({'state':state,'view':output(old,state,folder),'held':'Candidate rejected; prior floor continues: '+str(exc)}))
        # Existing WIP must settle before a layout or recipe swap. Never delete it.
        if (state['jobs'] or state['transit']) and not wip_compatible_install(state['plan'],p,state):
            old=state['plan']
            if not request.get('paused'):advance(old,state,request.get('seconds',6),False)
            return print(json.dumps({'held':'Applying candidate after current operations settle','state':state,'view':output(old,state,folder)}))
        ids={n['id'] for n in p['network']['nodes']}
        if any(n not in ids and sum(v.values()) for n,v in state['stock'].items()):raise ValueError('Cannot remove stocked station')
        previous={tile['id']:tile for tile in state['plan']['floor']['tiles']}
        current={tile['id']:tile for tile in p['floor']['tiles']}
        def footprint(tile):
            return (tile['x'],tile['y'],tile['w'],tile['h'],tile.get('rotation',0))
        state['lastEdit']={
            'time':state['time'],'from':state['layout'],'to':sig,
            'moved':sorted(key for key in current.keys() & previous.keys() if footprint(current[key])!=footprint(previous[key])),
            'added':sorted(current.keys()-previous.keys()),'removed':sorted(previous.keys()-current.keys()),
        }
        if state.get('enterprise_version'):
            treasury.commission(state,p,quote['total_usd'])
            state['last_capital_quote']={**quote,'at':state['time']}
        state['layout']=sig;state['plan']=p
    if not request.get('paused'):advance(p,state,request.get('seconds',6))
    print(json.dumps({'state':state,'view':output(p,state,folder)}))
if __name__=='__main__':main()
