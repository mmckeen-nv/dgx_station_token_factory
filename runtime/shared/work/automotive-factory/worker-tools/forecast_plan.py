"""Test a saved worker candidate against a copy of a real recorded floor state."""
import argparse
import json
import hashlib
import math
import os
import tempfile
import time
from pathlib import Path
from copy import deepcopy
from engine import advance, digest, load_plan, validate_plan
from place_station import get_snapshot
from diagnose_flow import transfer_delays
import enterprise
import conveyors
import treasury
from quote_plan import operating_geometry, quote


class DepartureJournal(list):
    """Observe every new customer receipt, including receipts evicted by the 24-row cap."""
    def __init__(self, retained, start):
        super().__init__(retained)
        self.start = start
        self.departures = []

    def append(self, row):
        super().append(row)
        if row.get("channel", "customer") != "customer":
            return
        elapsed = row["time"] - self.start
        if self.departures and self.departures[-1][0] == elapsed:
            self.departures[-1][1] += row["quantity"]
        else:
            self.departures.append([elapsed, row["quantity"]])


def completed_cycles(state):
    # Engine cycles increment on START. Exclude the one active job per station.
    return {node:count-int(node in state.get('jobs',{}))
            for node,count in state.get('cycles',{}).items()}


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

def replay(p, baseline, snapshot, seconds):
    s = deepcopy(snapshot)
    if isinstance(s['jobs'], list):
        s['jobs'] = {job['node']:job for job in s['jobs']}
    initial_cycles = completed_cycles(s)
    initial_produced = dict(s.get('produced', {}))
    initial_dealer = s.get('business',{}).get('sales',{}).get('dealer_units',0)
    source_time, source_layout, shipped = s['time'], s['layout'], s['shipped']
    journal = DepartureJournal(s["business"].get("recent_shipments", []), source_time)
    s["business"]["recent_shipments"] = journal
    if (s['jobs'] or s['transit']) and digest(p) != source_layout and not wip_compatible_install(baseline,p,s):
        while s['jobs'] or s['transit']:
            advance(baseline,s,min(6,seconds-(s['time']-source_time)),start_new=False)
            if s['time']-source_time>=seconds:
                raise ValueError('Forecast horizon ends before in-flight work is settled')
    nodes = {n['id'] for n in p['network']['nodes']}
    if any(k not in nodes and sum(v.values()) for k,v in s['stock'].items()):
        raise ValueError('Candidate removes a stocked station')
    if s.get('enterprise_version') and digest(p) != source_layout:
        s['plan'] = operating_geometry(s)
        quote = enterprise.quote_candidate(s, p)
        treasury.commission(s, p, quote['total_usd'])
    s['plan'] = p
    s['layout'] = digest(p)
    # The live host advances six seconds per invocation. Its production
    # allocations refresh at each boundary, so replay at that same cadence.
    remaining=seconds-(s["time"]-source_time)
    while remaining:
        chunk=min(remaining,6-(s["time"]-source_time)%6)
        advance(p,s,chunk)
        remaining-=chunk
    congestion=transfer_delays(p,s)
    final_cycles = completed_cycles(s)
    station_activity = {n['id']:{
        'completed_cycles':final_cycles.get(n['id'],0)-initial_cycles.get(n['id'],0),
        'ending_inventory':{k:v for k,v in s['stock'].get(n['id'],{}).items() if v},
        'ending_recipe':s.get('jobs',{}).get(n['id'],{}).get('recipe_id'),
        'buffer_capacity':n['buffer']}
        for n in p['network']['nodes']}
    production_delta = {k:v-initial_produced.get(k,0) for k,v in s.get('produced',{}).items()
                        if v!=initial_produced.get(k,0)}

    full = {n['id']:sum(s['stock'].get(n['id'],{}).values())
            for n in p['network']['nodes'] if sum(s['stock'].get(n['id'],{}).values()) >= n['buffer']}
    return {'station_activity':station_activity,'production_delta':production_delta,'mode':'offline_forecast','recorded_time':source_time,'recorded_layout':source_layout,
                      'customer_departures':journal.departures,
                      'longest_eligible_transfer_waits':congestion,
                      'customer_shipments':s['shipped']-shipped-(s.get('business',{}).get('sales',{}).get('dealer_units',0)-initial_dealer),
                      'candidate_layout':s['layout'],'elapsed_sim_seconds':seconds,'shipments_in_forecast':s['shipped']-shipped,
                      'ending_finance':treasury.view(s) if s.get('enterprise_version') else None,
                      'conveyors':conveyors.view(p,s),
                      'full_buffers':full,'quality_history':s.get('quality_history',{}),
                      'recent_forecast_receipts':[r for r in s['business'].get('recent_shipments',[]) if r.get('time',r.get('at',0))>source_time]}


STATE = Path("C:/Swarm/state")
WORK = Path("C:/Swarm/work/windows-01/deliverables/job-000000/automotive-factory")


def ensure_active(plant):
    identity = json.loads((STATE/"instance.json").read_text(encoding="utf-8-sig"))
    control = json.loads((STATE/"control.json").read_text(encoding="utf-8-sig"))
    if identity.get("id") != "windows-01" or not control.get("enabled") or control.get("human_control"):
        raise ValueError("Windows-01 is held or under manual control")
    if plant.get("paused") is not False or plant.get("warning") or time.time()-control.get("updated_at",0)>60:
        raise ValueError("Factory hold, pending layout or stale live control")


def atomic_write(path, data):
    fd,temp = tempfile.mkstemp(dir=path.parent,prefix=".factory-submit-")
    try:
        with os.fdopen(fd,"wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp,path)
    finally:
        Path(temp).unlink(missing_ok=True)


def conditional_submit(source, proposal_bytes, plant, baseline_bytes, summary, ceiling):
    # Called only by explicit worker opt-in, with a fresh live capture.
    import msvcrt
    canonical=WORK/"automotive-plan.json"
    candidate=validate_plan(json.loads(proposal_bytes.decode("utf-8-sig")))
    receipt=WORK/"capacity-decision.json"
    with (STATE/"factory-capacity-submit.lock").open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        try:
            latest=get_snapshot(None)
            ensure_active(latest)
            if (source.read_bytes()!=proposal_bytes or canonical.read_bytes()!=baseline_bytes or
                latest["layout"]!=plant["layout"] or latest["revision"]!=plant["revision"] or
                digest(validate_plan(json.loads(baseline_bytes.decode("utf-8-sig"))))!=latest["layout"]):
                raise ValueError("Operating floor, operator controls or candidate changed; rerun using fresh files")
            investment=quote(latest,candidate)
            cost=investment["installed_cost"]["total_usd"]
            finance=investment["cash_after_purchase"]
            improved=(summary["candidate_customer_units"]>summary["baseline_customer_units"]
                      and summary["candidate_units"]>summary["baseline_units"])
            if not improved:
                decision="held_no_shipment_gain"
            elif (cost>ceiling or cost>latest["factoryFinance"]["available_to_spend"]
                  or not finance["operating"] or not summary["candidate_ending_operating"]):
                decision="held_cost_or_cash"
            else:
                decision="submitted_for_host_acceptance"
            proof=dict(**summary,decision=decision,worker="windows-01",worker_turn=latest["worker"].get("turn"),
                       candidate_file=source.name,candidate_sha256=hashlib.sha256(proposal_bytes).hexdigest(),
                       source_layout=latest["layout"],candidate_layout=digest(candidate),
                       ceiling_usd=ceiling,quoted_capital_usd=cost,checked_sim_second=latest["time"])
            capture=json.dumps(plant,separators=(",",":"),allow_nan=False).encode()
            proof["matched_snapshot_sha256"]=hashlib.sha256(capture).hexdigest()
            proof["matched_snapshot_file"]="capacity-decision-snapshot.json"
            atomic_write(WORK/proof["matched_snapshot_file"],capture)
            if decision=="submitted_for_host_acceptance":
                atomic_write(canonical,proposal_bytes)
            atomic_write(receipt,json.dumps(proof,indent=2).encode())
            return proof
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)


def forecast_report(result):
    """Compact decision evidence; retain full ledgers in the companion artifact."""
    report = {k: result[k] for k in (
        'mode', 'recorded_time', 'recorded_layout', 'candidate_layout',
        'elapsed_sim_seconds', 'customer_shipments', 'shipments_in_forecast',
        'matched_baseline_shipments', 'forecast_shipment_delta', 'ending_finance') if k in result}
    verdict = result.get('matched_verdict')
    if verdict:
        report['matched_verdict'] = {k:v for k,v in verdict.items()
                                     if k not in ('customer_departures','candidate_eligible_waits','baseline_eligible_waits')}
        duration = result['elapsed_sim_seconds']
        report['customer_shipments_by_window'] = [
            {'start_s':start, 'end_s':min(start+3600,duration),
             **{name:sum(qty for elapsed,qty in rows if start < elapsed <= min(start+3600,duration))
                for name,rows in verdict['customer_departures'].items()}}
            for start in range(0,duration,3600)]
        report['ending_eligible_waits'] = {name:verdict.get(name,[])[:5]
            for name in ('baseline_eligible_waits','candidate_eligible_waits')}
    if 'station_activity' in result:
        report['completed_cycles_by_station'] = {
            name:{'baseline':result.get('baseline_station_activity',{}).get(name,{}).get('completed_cycles'),
                  'candidate':activity['completed_cycles']}
            for name,activity in result['station_activity'].items()}
        report['station_inventory_evidence'] = 'Full result contains station_activity, baseline_station_activity, production_delta and baseline_production_delta.'
        report['station_activity'] = result['station_activity']
    return report


def capacity_reachability(plan, snapshot):
    """Optimistic material reachability, not a production schedule or design."""
    import station_capital
    limits=station_capital.storage_limits(plan,snapshot['storage_anchor'])
    caps={n['id']:min(n['buffer'],limits[n['id']]) for n in plan['network']['nodes']}
    reachable=set(plan['raw_materials'])
    reachable.update(item for stock in snapshot.get('stock',{}).values() for item,q in stock.items() if q>0)
    recipes=plan['network']['recipes']
    changed=True
    while changed:
        changed=False
        for r in recipes:
            if sum(r['input'].values())<=caps[r['node']] and set(r['input'])<=reachable:
                extra=set(r['output'])-reachable
                if extra:reachable.update(extra);changed=True
    ordered={o['sku'] for o in snapshot.get('business',{}).get('open_orders',[]) if o['remaining']>0}
    blockers=[{'station':r['node'],'recipe':r['id'],'required_input_units':sum(r['input'].values()),'effective_capacity':caps[r['node']],'inputs':r['input']} for r in recipes if sum(r['input'].values())>caps[r['node']]]
    return {'ordered_products_reachable':sorted(ordered & reachable),'ordered_products':sorted(ordered),'capacity_blockers':blockers,
            'assumptions':'Optimistically ignores rates, travel, labor, admission contention and financing; passing is not proof of throughput. Failing means no ordered SKU can be reached even under those optimistic assumptions. Existing on-hand items and all raw material types are allowed as starting inputs.'}

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('folder', type=Path, help='Candidate JSON file or folder containing automotive-plan.json')
    ap.add_argument('--snapshot', type=Path, help='JSON snapshot; defaults to current live plant')
    ap.add_argument('--baseline', type=Path, help='Recorded baseline directory (optional)')
    ap.add_argument('--full-output', action='store_true', help='Print full result; default prints compact decision evidence and saves the full forecast beside the candidate')
    ap.add_argument('--compare', action='store_true', help='Replay the same clock, inventory, orders and seed on both floors')
    ap.add_argument('--seconds', type=int, default=3600)
    ap.add_argument('--commission-if-improved',action='store_true',help='Submit this saved Windows-01 candidate only after a matched customer and total shipment gain, fresh finance/hold checks, and an explicit cost ceiling')
    ap.add_argument('--max-capital-usd',type=float,help='Maximum acceptable simulated investment for conditional submission')
    args = ap.parse_args()
    submit=args.commission_if_improved
    if submit and (not args.compare or args.snapshot or args.baseline or args.max_capital_usd is None or
                   not math.isfinite(args.max_capital_usd) or args.max_capital_usd<0):
        ap.error("Conditional submission requires --compare, a fresh live snapshot, and a finite nonnegative --max-capital-usd")
    if not submit and args.max_capital_usd is not None:ap.error("Supply a ceiling with --commission-if-improved")
    if submit:
        source=args.folder.resolve(strict=True)
        if (os.name!="nt" or source.parent!=WORK.resolve() or source.suffix.lower()!=".json" or
                source.name.lower() in ("automotive-plan.json","capacity-decision.json") or args.folder.is_symlink()):
            ap.error("Choose a saved scratch JSON inside Windows-01's automotive output folder")
        proposal_bytes=source.read_bytes()
        baseline_bytes=(WORK/"automotive-plan.json").read_bytes()

    if not 1 <= args.seconds <= 28800:
        ap.error('Choose 1..28800 simulated seconds')
    snapshot=get_snapshot(args.snapshot)
    if submit:ensure_active(snapshot)
    baseline=load_plan(args.baseline) if args.baseline else validate_plan(operating_geometry(snapshot))
    if digest(baseline) != snapshot['layout']:
        ap.error('Baseline does not match the captured layout')
    candidate=validate_plan(json.loads(args.folder.read_text(encoding="utf-8-sig"))) if args.folder.is_file() else load_plan(args.folder)
    if submit and digest(candidate)!=digest(validate_plan(json.loads(proposal_bytes.decode("utf-8-sig")))):
        ap.error("Candidate changed before replay")
    feasibility=capacity_reachability(candidate,snapshot)
    if feasibility['ordered_products'] and not feasibility['ordered_products_reachable']:
        raise ValueError('Candidate cannot produce any current ordered vehicle under its recipe/capacity constraints: '+json.dumps(feasibility,separators=(',',':')))
    result=replay(candidate,baseline,snapshot,args.seconds)
    if args.compare:
        other=replay(baseline,baseline,snapshot,args.seconds)
        result["baseline_station_activity"]=other["station_activity"]
        result["baseline_production_delta"]=other["production_delta"]
        result["matched_baseline_shipments"]=other["shipments_in_forecast"]
        result["forecast_shipment_delta"]=result["shipments_in_forecast"]-other["shipments_in_forecast"]
        summary={"baseline_customer_units":other["customer_shipments"],"candidate_customer_units":result["customer_shipments"],
                 "customer_departures":{"baseline":other["customer_departures"],"candidate":result["customer_departures"]},
                 "baseline_units":other["shipments_in_forecast"],"candidate_units":result["shipments_in_forecast"],
                 "candidate_ending_operating":(result["ending_finance"] or {}).get("operating"),
                 "elapsed_sim_seconds":args.seconds,"start_sim_second":snapshot["time"],
                 "candidate_eligible_waits":result["longest_eligible_transfer_waits"],
                 "baseline_eligible_waits":other["longest_eligible_transfer_waits"]}
        verdict=conditional_submit(source,proposal_bytes,snapshot,baseline_bytes,summary,args.max_capital_usd) if submit else summary
        result={"matched_verdict":verdict,**result}
    artifact = (args.folder if args.folder.is_file() else args.folder/'automotive-plan.json').with_suffix('.forecast.json')
    atomic_write(artifact,json.dumps(result,separators=(',',':'),allow_nan=False).encode())
    report = result if args.full_output else forecast_report(result)
    report['full_result_file'] = str(artifact)
    print(json.dumps(report,separators=(',',':'),allow_nan=False))

if __name__=='__main__':
    try:main()
    except (ValueError, OSError, KeyError) as exc:raise SystemExit(str(exc))
