"""Rank capacity bounds for the current open-order mix using the operating BOM."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

import workforce
import conveyors
from place_station import get_snapshot
from quote_plan import operating_geometry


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
    """Expose current recipe constraints without selecting a factory intervention."""
    jobs=state.get('jobs',{})
    if isinstance(jobs,list): jobs={j['node']:j for j in jobs}
    assigned=Counter()
    for job in jobs.values(): assigned.update(job.get('resources',{}))
    attendance=1-state['controls']['absence']/100
    capacities={name:workforce.available_crews(plan,name,attendance) if spec.get('human') else spec['count']
                for name,spec in plan['resources'].items()}
    result={}
    for node in plan['network']['nodes']:
        key=node['id'];inventory=state.get('stock',{}).get(key,{})
        capacity=min(node['buffer'],state.get('physicalBufferLimits',{}).get(key,node['buffer']))
        room=capacity-sum(inventory.values())-sum(t['qty'] for t in state.get('transit',[]) if t['to']==key)-sum(jobs.get(key,{}).get('output',{}).values())
        missing=Counter();crew=Counter();space=0;eligible=0;count=0
        for recipe in plan['network']['recipes']:
            if recipe['node']!=key:continue
            count+=1
            absent=[]
            for item,quantity in recipe['input'].items():
                available=inventory.get(item,0)
                if item in recipe['output']:available-=state.get('ready',{}).get(key,{}).get(item,0)
                if available<quantity:absent.append(item)
            busy=[pool for pool,q in recipe.get('resources',{}).items() if assigned[pool]+q>capacities[pool]]
            no_room=max(0,room)+sum(recipe['input'].values())<sum(recipe['output'].values())
            missing.update(absent);crew.update(busy);space+=int(no_room)
            eligible+=int(not absent and not busy and not no_room)
        result[key]={'active_recipe':jobs.get(key,{}).get('recipe_id'),'recipe_count':count,
                     'currently_feasible_recipes':eligible,'missing_material_recipe_counts':dict(missing),
                     'unavailable_crew_recipe_counts':dict(crew),'insufficient_space_recipe_count':space,
                     'physical_capacity':capacity,'occupied_units':sum(inventory.values()),
                     'actual_inventory':{k:v for k,v in inventory.items() if v},
                     'per_item_admission_limits':node.get('input_limits',{}),
                     'recipe_input_batch_sizes':sorted({sum(r['input'].values()) for r in plan['network']['recipes'] if r['node']==key}),
                     'recipes_exceeding_total_capacity':[{'recipe':r['id'],'inputs':r['input'],'required_units':sum(r['input'].values())} for r in plan['network']['recipes'] if r['node']==key and sum(r['input'].values())>capacity]}
    return result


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
                station_activity=operation_readiness(plan,state),
                conveyors=conveyors.view(plan,state),
                limiting_bounds=sorted(rows, key=lambda row: row["ideal_units_per_hour"])[:10],
                longest_eligible_transfer_waits=transfer_delays(plan,state) if "floor" in plan else [],
                unresolved_materials=sorted(unresolved),
                assumptions="Ideal rates use open SKU mix, equivalent recipes split evenly, nominal processing and material supply. Direct labor covers recipe reservations at standard crew size and excludes support, changeover, rework and relief. Compare a candidate in forecast.cmd --compare for buffer, routing, absence, failures and changeover effects.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path)
    parser.add_argument('--section', choices=['all','capacity','production','transport','receiving'],default='all',help='Select observed constraints without choosing a design. Production is current recipe readiness; use forecasts for measured throughput.')
    args=parser.parse_args(); result=assess(get_snapshot(args.snapshot))
    fields={'capacity':['limiting_bounds','assumptions'],'production':['station_activity'],'transport':['longest_eligible_transfer_waits','conveyors'],'receiving':['receiving_constraints']}
    if args.section!='all':result={k:result[k] for k in ['layout','sim_second']+fields[args.section]}
    print(json.dumps(result,indent=2))
