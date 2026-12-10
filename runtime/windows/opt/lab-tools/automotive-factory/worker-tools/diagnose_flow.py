"""Rank capacity bounds for the current open-order mix using the operating BOM."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

import workforce
import conveyors
import business
import production_schedule
import vehicle_sales
from place_station import get_snapshot
from quote_plan import operating_geometry
from flow_metrics import TARGET_PER_HOUR


def production_allocations(plan, state):
    """Use the scheduler's own demand gate, accepting both API and engine jobs."""
    if not business.enabled(plan):
        return {}
    jobs=state.get('jobs',{})
    if isinstance(jobs,list):jobs={j['node']:j for j in jobs}
    return production_schedule.allocations(plan,{**state,'jobs':jobs})


def shipping_constraints(plan, state, forecast_horizon_s=28800):
    """Describe finished-stock blockers and future offers; never choose a layout."""
    allocations=production_allocations(plan,state)
    if not allocations:return {'available':False,'reason':'Mixed-model scheduling is not enabled'}
    node=next((n for n in plan['network']['nodes'] if n['id']=='outbound'),None)
    if not node:return {'available':False,'reason':'No outbound node exists'}
    orders=Counter()
    for row in state['business']['open_orders']:orders[row['sku']]+=row['remaining']
    final_items={}
    for r in plan['network']['recipes']:
        key=production_schedule.job_key(r)
        if key:
            for item,qty in r['output'].items():
                if qty>r['input'].get(item,0):final_items[item]=key
    jobs=state.get('jobs',{})
    jobs=list(jobs.values()) if isinstance(jobs,dict) else jobs
    committed=Counter()
    for items in [*state['stock'].values(),*(j.get('output',{}) for j in jobs),
                  *({t['item']:t['qty']} for t in state.get('transit',[]))]:
        for item,qty in items.items():
            if item in final_items:committed[final_items[item]]+=qty
    stock=state['stock'].get('outbound',{})
    ready=state.get('ready',{}).get('outbound',{})
    has_recipe=any(r['node']=='outbound' for r in plan['network']['recipes'])
    dispatchable=vehicle_sales.finished(stock,ready,has_recipe,business.MODELS,business.COLORS)
    capacity=min(node['buffer'],state.get('physicalBufferLimits',{}).get('outbound',node['buffer']))
    reserved_inbound=sum(t['qty'] for t in state.get('transit',[]) if t['to']=='outbound')
    reserved_output=sum(sum(j.get('output',{}).values()) for j in jobs if j.get('node')=='outbound')
    now=state['time'];interval=vehicle_sales.DEALER_INTERVAL
    next_visit=max(now,state['business'].get('sales',{}).get('next_dealer_at',(now//interval+1)*interval))
    next_offers={}
    for offset in range(len(business.MODELS)*len(business.COLORS)):
        at=next_visit if offset==0 else ((next_visit//interval)+offset)*interval
        slot=at//interval;k=(slot*5+state.get('seed',0))%(len(business.MODELS)*len(business.COLORS))
        model=list(business.MODELS)[k%len(business.MODELS)]
        key=business.sku(model,business.COLORS[k//len(business.MODELS)])
        next_offers.setdefault(key,at)
    rows=[]
    for key,allocation in allocations.items():
        offer=next_offers.get(key);wait=offer-now if offer is not None else None
        rows.append(dict(sku=key,open_customer_units=orders[key],committed_finished_or_final_wip=committed[key],
                         remaining_customer_allocation=allocation['customer'],remaining_build_allocation=allocation['free'],
                         outbound_on_hand=stock.get(key,0),outbound_dispatchable=dispatchable.get(key,0),
                         next_matching_dealer_offer_at=offer,next_matching_dealer_offer_in_s=wait,
                         matching_dealer_offer_beyond_forecast=wait is not None and wait>forecast_horizon_s))
    return dict(available=True,capacity=capacity,occupied=sum(stock.values()),reserved_inbound=reserved_inbound,
                reserved_output=reserved_output,free_slots=max(0,capacity-sum(stock.values())-reserved_inbound-reserved_output),
                stock_per_sku=production_schedule.policy(plan)[0],dealer_enabled=plan.get('dealer_stock_sales',True),
                dealer_interval_s=interval,forecast_horizon_s=forecast_horizon_s,by_sku=rows,
                rules='Customer dispatch requires a matching open order. Dealer visits have finite independent SKU demand; an offer is not a guaranteed sale. Finished stock for an unmatched SKU can occupy outbound while other orders wait. Upstream operations and input admission inherit supported vehicle demand from recipe dependencies; shared components remain eligible while any supported variant has allocation, and committed final WIP may finish. The marriage scheduler starts only within remaining build allocation. Lowering stock targets does not remove existing inventory. Physical capacity and paid floor space remain enforced.')


def transfer_delays(plan, state, count=4):
    routes={(r["from"],r["to"],r["item"]):r for r in plan["floor"].get("routes",[])}
    limits=state.get("physicalBufferLimits",{})
    node_caps={n["id"]:min(n["buffer"],limits.get(n["id"],n["buffer"])) for n in plan["network"]["nodes"]}
    rows=[]
    for key,entered in sorted(state.get("dispatchWaiting",{}).items(), key=lambda item:item[1]):
        source,dest,item=key.split("|",2)
        route=routes.get((source,dest,item))
        if not route:continue
        waiting=state["time"]-entered
        if waiting<=0:continue
        rows.append({"material":item,"from":source,"to":dest,"wait_s":waiting,
                     "on_hand_at_source":state["stock"].get(source,{}).get(item,0),
                     "on_hand_at_destination":state["stock"].get(dest,{}).get(item,0),
                     "destination_fill":sum(state["stock"].get(dest,{}).values()),
                     "destination_slots":node_caps[dest],"route_tiles":len(route["cells"])})
        if len(rows)>=count:break
    return rows


def receiving_constraints(state):
    node = next(n for n in state["network"]["nodes"] if n["id"] == "recv_raw")
    stock = state["stock"].get("recv_raw", {})
    capacity = min(node["buffer"], state.get("physicalBufferLimits", {}).get("recv_raw", node["buffer"]))
    reserved = sum(t["qty"] for t in state.get("transit", []) if t["to"] == "recv_raw")
    jobs = state.get("jobs", [])
    jobs = jobs.values() if isinstance(jobs, dict) else jobs
    returning = sum(sum(j.get("output", {}).values()) for j in jobs if j.get("node") == "recv_raw")
    used = sum(stock.values())
    return dict(capacity=capacity, occupied=used, reserved_inbound=reserved, reserved_output=returning,
                free_slots=max(0, capacity-used-reserved-returning),
                inventory={k:v for k,v in stock.items() if v},
                input_limits=node.get("input_limits", {}),
                due_deliveries=[dict(item=p["item"], remaining=p["remaining"], overdue_seconds=state["time"]-p["due"])
                    for p in state.get("openPO", []) if p["due"] <= state["time"] and p["remaining"] > 0],
                rules="Supplier due dates do not guarantee unloading. Physical receiving capacity is shared across items. On-hand stock and reservations consume room; per-item input limits may further constrain admission. A due purchase order cannot unload without space. Inventory already received is not removed by lowering a target or input limit. Storage expansion requires paid capacity and valid non-overlapping floor area. No inventory is granted or discarded by this diagnostic.")


def operation_readiness(plan, state):
    """Expose local constraints, not a promise that a recipe will dispatch."""
    jobs=state.get('jobs',{})
    if isinstance(jobs,list): jobs={j['node']:j for j in jobs}
    assigned=Counter()
    for job in jobs.values(): assigned.update(job.get('resources',{}))
    attendance=1-state['controls']['absence']/100
    capacities={name:workforce.available_crews(plan,name,attendance) if spec.get('human') else spec['count']
                for name,spec in plan['resources'].items()}
    result={}
    allocations=production_allocations(plan,state)
    recipe_demand,admission_demand=production_schedule.pre_marriage_demand(plan) if allocations else ([],{})
    recipe_demand={id(recipe):keys for recipe,keys in zip(plan['network']['recipes'],recipe_demand)}
    def demand_exhausted(keys):
        return bool(keys) and not any(allocations[sku]['free']>0 for sku in keys)
    # Use the scheduler's dependency result for material already occupying any
    # node, including pure storage. Do not classify committed final WIP or a
    # material with an unrestricted consumer as blocked by upstream demand.
    material_demand=defaultdict(set);unrestricted_materials=set();max_input_batch={}
    for recipe in plan['network']['recipes']:
        keys=recipe_demand.get(id(recipe),())
        if recipe.get('process_stage')=='marriage' and allocations:
            key=production_schedule.job_key(recipe)
            if key in allocations:keys={key}
        for item,quantity in recipe['input'].items():
            max_input_batch[item]=max(max_input_batch.get(item,0),quantity)
            if keys:material_demand[item].update(keys)
            else:unrestricted_materials.add(item)
        for item in recipe['output']:
            if keys and recipe.get('process_stage') not in production_schedule.FINAL_STAGES:
                material_demand[item].update(keys)
            else:unrestricted_materials.add(item)
    for node in plan['network']['nodes']:
        key=node['id'];inventory=state.get('stock',{}).get(key,{})
        capacity=min(node['buffer'],state.get('physicalBufferLimits',{}).get(key,node['buffer']))
        room=capacity-sum(inventory.values())-sum(t['qty'] for t in state.get('transit',[]) if t['to']==key)-sum(jobs.get(key,{}).get('output',{}).values())
        missing=Counter();crew=Counter();space=0;eligible=0;count=0;demand_blocked=[];batch_blocked=[]
        unevaluated={'station outage timing','global execution/solvency holds'}
        for recipe in plan['network']['recipes']:
            if recipe['node']!=key:continue
            count+=1
            absent=[]
            for item,quantity in recipe['input'].items():
                available=inventory.get(item,0)
                if not business.enabled(plan) or item in recipe['output']:
                    available-=state.get('ready',{}).get(key,{}).get(item,0)
                if available<quantity:absent.append(item)
            busy=[pool for pool,q in recipe.get('resources',{}).items() if assigned[pool]+q>capacities[pool]]
            no_room=max(0,room)+sum(recipe['input'].values())<sum(recipe['output'].values())
            missing.update(absent);crew.update(busy);space+=int(no_room)
            sku=production_schedule.job_key(recipe)
            upstream_keys=recipe_demand.get(id(recipe),())
            no_upstream_demand=demand_exhausted(upstream_keys)
            no_marriage_demand=bool(allocations and recipe.get('process_stage')=='marriage' and sku and
                                    allocations[sku]['free']<sum(recipe['output'].values()))
            no_demand=no_upstream_demand or no_marriage_demand
            no_batch_room=node.get('shop') in ('receiving','chassis') and any(
                inventory.get(item,0)-recipe['input'].get(item,0)+quantity > max(quantity,max_input_batch.get(item,0))
                for item,quantity in recipe['output'].items())
            if no_batch_room:batch_blocked.append(recipe.get('id'))
            if len(recipe['input'])>1 and node.get('shop')!='chassis':
                unevaluated.add('compatible-kit selection')
            if recipe.get('process_stage')=='powertrain_install':
                unevaluated.add('downstream selected-kit admission for powertrain output')
            if no_marriage_demand:
                demand_blocked.append({'recipe':recipe['id'],'sku':sku,'remaining_build_allocation':allocations[sku]['free']})
            elif no_upstream_demand:
                demand_blocked.append({'recipe':recipe['id'],'gate':'pre_marriage',
                                       'supported_skus':sorted(upstream_keys),'remaining_build_allocation':0})
            eligible+=int(key not in jobs and not absent and not busy and not no_room and not no_demand and not no_batch_room)
        occupied_without_demand=[dict(item=item,units=quantity,
            ready_units=min(quantity,max(0,state.get('ready',{}).get(key,{}).get(item,0))),
            supported_skus=sorted(material_demand[item]))
            for item,quantity in sorted(inventory.items())
            if quantity>0 and item not in unrestricted_materials and demand_exhausted(material_demand.get(item,()))]
        result[key]={'active_recipe':jobs.get(key,{}).get('recipe_id'),'recipe_count':count,
                     'station_busy':key in jobs,'recipes_passing_local_checks':eligible,
                     'readiness_scope':'Local material, crew, physical space, demand, station occupancy and one-batch output checks. A passing recipe is not guaranteed to dispatch.',
                     'unevaluated_dispatch_guards':sorted(unevaluated),
                     'missing_material_recipe_counts':dict(missing),
                     'unavailable_crew_recipe_counts':dict(crew),'insufficient_space_recipe_count':space,
                     'one_batch_backpressure_recipe_count':len(batch_blocked),
                     'one_batch_backpressure_recipes':batch_blocked,
                     'demand_blocked_recipes':demand_blocked,
                     'demand_blocked_recipe_count':len(demand_blocked),
                     'pre_marriage_demand_blocked_recipe_count':sum(r.get('gate')=='pre_marriage' for r in demand_blocked),
                     'demand_blocked_inbound_materials':{item:sorted(keys) for (station,item),keys in admission_demand.items()
                         if station==key and demand_exhausted(keys)},
                     'physical_capacity':capacity,'occupied_units':sum(inventory.values()),
                     'reserved_inbound_units':sum(t['qty'] for t in state.get('transit',[]) if t['to']==key),
                     'reserved_job_output_units':sum(jobs.get(key,{}).get('output',{}).values()),
                     'free_slots':max(0,room),
                     'actual_inventory':{k:v for k,v in inventory.items() if v},
                     'occupied_without_remaining_build_allocation':occupied_without_demand,
                     'occupied_without_remaining_build_allocation_units':sum(row['units'] for row in occupied_without_demand),
                     'occupied_without_remaining_build_allocation_scope':'Existing pre-marriage material with all supported vehicle allocations covered. It still occupies physical capacity; this is not scrap, an instruction to discard it, or a forecast of future demand.',
                     'per_item_admission_limits':node.get('input_limits',{}),
                     'recipe_input_batch_sizes':sorted({sum(r['input'].values()) for r in plan['network']['recipes'] if r['node']==key}),
                     'recipes_exceeding_total_capacity':[{'recipe':r['id'],'inputs':r['input'],'required_units':sum(r['input'].values())} for r in plan['network']['recipes'] if r['node']==key and sum(r['input'].values())>capacity]}
    return result


def compact_summary(state, node=None):
    """Bound terminal output while preserving current measurements and caveats."""
    plan=operating_geometry(state)
    activity=operation_readiness(plan,state)
    if node is not None and node not in activity:raise ValueError('Unknown station: '+node)
    ranked=sorted(activity, key=lambda key:(
        -activity[key]['occupied_without_remaining_build_allocation_units'],
        activity[key]['free_slots']>0,
        activity[key]['station_busy'],key))
    selected=[node] if node is not None else ranked[:8]
    rows=[]
    for key in selected:
        row=activity[key]
        stock=sorted(row['actual_inventory'].items(),key=lambda pair:(-pair[1],pair[0]))
        blocked=row['occupied_without_remaining_build_allocation']
        rows.append(dict(node=key,capacity=row['physical_capacity'],occupied=row['occupied_units'],
            reserved=row['reserved_inbound_units']+row['reserved_job_output_units'],free=row['free_slots'],
            active_recipe=row['active_recipe'],recipes_passing_local_checks=row['recipes_passing_local_checks'],
            zero_allocation_occupied_units=row['occupied_without_remaining_build_allocation_units'],
            largest_stock=dict(stock[:3]),other_stock_material_count=max(0,len(stock)-3),
            zero_allocation_materials=[dict(item=r['item'],units=r['units'],ready_units=r['ready_units']) for r in blocked[:3]],
            other_zero_allocation_material_count=max(0,len(blocked)-3)))
    sales=state.get('vehicleSales',{})
    pace=sales.get('dispatch_pace',{})
    return dict(layout=state['layout'],sim_second=state['time'],shipped_total=state.get('shipped'),
        open_units=sales.get('open_units',sum(o['remaining'] for o in state.get('business',{}).get('open_orders',[]))),
        customer_flow=dict(target_per_hour=TARGET_PER_HOUR,
            required_per_hour_to_meet_order_deadlines=sales.get('required_dispatch_per_hour'),
            measured_per_hour=pace.get('customer_per_hour',sales.get('recent_customer_dispatch_per_hour')),
            measured_window_seconds=pace.get('observed_seconds'),complete_window=pace.get('complete_window'),
            scope='Measured dispatch rate from the captured API. An hourly average does not prove one customer vehicle in every 15-minute window.'),
        station_counts=dict(total=len(activity),active=sum(r['station_busy'] for r in activity.values()),
            with_local_check_candidates=sum(r['recipes_passing_local_checks']>0 for r in activity.values()),
            full=sum(r['free_slots']==0 for r in activity.values()),shown=len(rows),omitted=len(activity)-len(rows)),
        station_constraints=rows,longest_eligible_transfer_waits=transfer_delays(plan,state,count=4) if 'floor' in plan else [],
        scope='Station rows prioritize occupied zero-allocation material and full buffers. Local recipe checks do not evaluate compatible-kit selection, downstream wanted gates, outage timing or global execution/solvency holds. Transfer waits cover eligible queued moves; a full destination may prevent a move from entering that queue. No inventory is discarded and no factory change is chosen.',
        inspect_station='--section production --node <exact station id>')


def selected_report(state, section='all', node=None):
    if node is not None and section not in ('summary','production'):
        raise ValueError('--node requires --section production or --section summary')
    if section=='summary':return compact_summary(state,node)
    if section=='production' and node is not None:
        activity=operation_readiness(operating_geometry(state),state)
        if node not in activity:raise ValueError('Unknown station: '+node)
        return dict(layout=state['layout'],sim_second=state['time'],station_activity={node:activity[node]})
    result=assess(state)
    fields={'capacity':['limiting_bounds','assumptions'],'production':['station_activity','shipping_constraints'],'transport':['longest_eligible_transfer_waits','conveyors'],'receiving':['receiving_constraints'],'shipping':['shipping_constraints']}
    return result if section=='all' else {k:result[k] for k in ['layout','sim_second']+fields[section]}


def assess(state):
    plan = operating_geometry(state)
    recipes = plan["network"]["recipes"]
    pool_seconds = Counter()
    machine_seconds = Counter()
    raw_units = Counter()
    machine_stages = defaultdict(Counter)
    suppliers = defaultdict(list)
    orders = Counter()
    for row in state["business"]["open_orders"]:
        orders[row["sku"]] += row["remaining"]
    total = sum(orders.values())
    for recipe in recipes:
        for item, produced in recipe["output"].items():
            if produced > recipe["input"].get(item, 0):
                suppliers[item].append(recipe)
    unresolved = set()

    def charge(item, units, path):
        if item in plan["raw_materials"]:
            raw_units[item] += units
            return
        options = suppliers.get(item, [])
        if not options or item in path:
            unresolved.add(item)
            return
        # Split interchangeable operations evenly. Net out pass-through items
        # returned by inspection/trim; they are not consumed a second time.
        for r in options:
            batches = units / len(options) / (r["output"][item] - r["input"].get(item, 0))
            work = batches * r["time_s"]
            machine_seconds[r["node"]] += work
            machine_stages[r["node"]][r.get("process_stage") or r["id"]] += work
            for pool, amount in r.get("resources", {}).items():
                pool_seconds[pool] += work * amount
            for material, quantity in r["input"].items():
                needed = quantity - r["output"].get(material, 0)
                if needed > 0:
                    charge(material, batches*needed, path | {item})

    for item, count in orders.items():
        if count:
            charge(item, count/total, set())
    now = state["time"]
    observed = min(360, max(0, now - (state.get("lastEdit") or {}).get("time", 0)))
    busy = Counter()
    current_jobs = state["jobs"]
    jobs = current_jobs.values() if isinstance(current_jobs, dict) else current_jobs
    for job in [*state["recentJobs"], *jobs]:
        busy[job["node"]] += max(0, min(job["end_t"], now) - max(now-observed, job["t"]))
    limits = state.get("physicalBufferLimits", {})
    rows = []
    for node, seconds in machine_seconds.items():
        rows.append(dict(type="station", id=node, ideal_units_per_hour=3600/seconds,
                         process_seconds_per_vehicle=seconds,
                         observed_busy_fraction=busy[node]/observed if observed else None,
                         on_hand=sum(state["stock"].get(node, {}).values()),
                         physical_capacity=limits.get(node),
                         largest_operations=[name for name, _ in machine_stages[node].most_common(3)]))
    direct_labor_seconds = 0
    attendance = 1 - state['controls']['absence'] / 100
    for pool, seconds in pool_seconds.items():
        resource = plan["resources"][pool]
        human = resource.get("human", False)
        capacity = workforce.available_crews(plan, pool, attendance) if human else resource["count"]
        row = dict(type="crew_or_resource", id=pool, ideal_units_per_hour=3600*capacity/seconds,
                   assigned_capacity=capacity, resource_seconds_per_vehicle=seconds)
        if human:
            people = workforce.crew_size(plan, pool)
            row.update(people_per_crew=people, direct_person_seconds_per_vehicle=seconds*people)
            direct_labor_seconds += seconds*people
        rows.append(row)
    for item, units in raw_units.items():
        rate = plan["raw_materials"][item]["per_shift"]/8
        if item == state["controls"]["material"]:
            rate *= state["controls"]["supply"]/100
        rows.append(dict(type="supplier", id=item, ideal_units_per_hour=rate/units, material_units_per_vehicle=units))
    pace = state.get("vehicleSales", {}).get("required_dispatch_per_hour")
    labor_hours = direct_labor_seconds / 3600 if total and not unresolved else None
    return dict(layout=state["layout"], sim_second=now, open_units=total, observed_seconds=observed,
                direct_person_hours_per_vehicle=labor_hours,
                ideal_direct_people_at_required_pace=labor_hours*pace if labor_hours is not None and pace is not None else None,
                spendable_cash=state.get("factoryFinance", {}).get("available_to_spend"),
                required_customer_units_per_hour=state.get("vehicleSales", {}).get("required_dispatch_per_hour"),
                receiving_constraints=receiving_constraints(state),
                shipping_constraints=shipping_constraints(plan,state),
                station_activity=operation_readiness(plan,state),
                conveyors=conveyors.view(plan,state),
                limiting_bounds=sorted(rows, key=lambda row: row["ideal_units_per_hour"])[:10],
                longest_eligible_transfer_waits=transfer_delays(plan,state) if "floor" in plan else [],
                unresolved_materials=sorted(unresolved),
                assumptions="Ideal rates use open SKU mix, equivalent recipes split evenly, nominal processing and material supply. Direct labor covers recipe reservations at standard crew size and excludes support, changeover, rework and relief. Compare a candidate in forecast.cmd --compare for buffer, routing, absence, failures and changeover effects.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path)
    parser.add_argument('--section', choices=['all','summary','capacity','production','transport','receiving','shipping'],default='all',help='Start with summary for bounded observed constraints, then production --node for exact local checks. Use matched forecasts for measured improvements.')
    parser.add_argument('--node',help='Exact station id for summary or production; does not choose a factory change.')
    args=parser.parse_args(argv)
    try:result=selected_report(get_snapshot(args.snapshot),args.section,args.node)
    except ValueError as exc:parser.error(str(exc))
    # Windows CRLF and nested terminal envelopes amplify pretty JSON beyond
    # the native output limit. Preserve every summary fact in compact JSON.
    print(json.dumps(result,separators=(',',':')) if args.section=='summary' or args.node is not None else json.dumps(result,indent=2))


if __name__ == "__main__":
    main()
