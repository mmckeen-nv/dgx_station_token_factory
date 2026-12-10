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
from diagnose_flow import transfer_delays, shipping_constraints
import engine
import production_schedule
import station_capital
import enterprise
import conveyors
import treasury
from quote_plan import operating_geometry, quote
from flow_metrics import evaluate_improvement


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


def simulation_sources():
    """Fingerprint of the modules loaded by this interpreter."""
    return engine.simulation_sources()


def require_live_parity(plant):
    expected=simulation_sources()
    actual=plant.get('simulation_sources')
    if not isinstance(actual,dict) or any(actual.get(name)!=digest for name,digest in expected.items()):
        raise ValueError('Live host/worker simulator provenance is missing or different; do not forecast or commission until engine and schedule match. '+json.dumps({'host':actual,'worker':expected},separators=(',',':')))


def snapshot_provenance(snapshot):
    actual=simulation_sources();recorded=snapshot.get('simulation_sources')
    same=isinstance(recorded,dict) and all(recorded.get(name)==digest for name,digest in actual.items())
    return {'snapshot_simulation_sources':recorded,'snapshot_source_parity':'matched' if same else 'historical_or_unknown',
            'snapshot_source_notice':('Snapshot and executing runtime match.' if same else 'Historical state replayed using the explicitly reported executing runtime. This is not proof of its original historical outcome and cannot authorize commissioning without live parity checks.')}


def compact_shipping(report):
    """Keep physical dock occupancy and matching demand visible in terminal output."""
    result={k:report[k] for k in ('available','reason','capacity','occupied','reserved_inbound',
            'reserved_output','free_slots','stock_per_sku','dealer_enabled') if k in report}
    result['finished_stock']=[{k:row[k] for k in ('sku','outbound_on_hand','outbound_dispatchable',
        'open_customer_units','remaining_customer_allocation','remaining_build_allocation',
        'next_matching_dealer_offer_at','next_matching_dealer_offer_in_s') if k in row}
        for row in report.get('by_sku',[]) if row['outbound_on_hand'] or row['outbound_dispatchable']]
    return result


def forecast_shipping(plan, state, horizon):
    # API snapshots can carry the OLD layout's physical limits. Compute limits
    # from this candidate's paid geometry before explaining its forecast queues.
    limits=(station_capital.storage_limits(plan,state['storage_anchor'])
            if 'storage_anchor' in state else state.get('physicalBufferLimits',{}))
    return shipping_constraints(plan,{**state,'physicalBufferLimits':limits},horizon)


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

def replay(p, baseline, snapshot, seconds, progress=None):
    s = deepcopy(snapshot)
    if isinstance(s['jobs'], list):
        s['jobs'] = {job['node']:job for job in s['jobs']}
    initial_cycles = completed_cycles(s)
    initial_produced = dict(s.get('produced', {}))
    initial_dealer = s.get('business',{}).get('sales',{}).get('dealer_units',0)
    source_time, source_layout, shipped = s['time'], s['layout'], s['shipped']
    if progress:progress(0)
    journal = DepartureJournal(s["business"].get("recent_shipments", []), source_time)
    s["business"]["recent_shipments"] = journal
    if (s['jobs'] or s['transit']) and digest(p) != source_layout and not wip_compatible_install(baseline,p,s):
        while s['jobs'] or s['transit']:
            advance(baseline,s,min(6,seconds-(s['time']-source_time)),start_new=False)
            if progress:progress(s['time']-source_time)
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
    shipping_windows=[]
    while remaining:
        chunk=min(remaining,6-(s["time"]-source_time)%6)
        advance(p,s,chunk)
        remaining-=chunk
        if progress:progress(s['time']-source_time)
        elapsed=s['time']-source_time
        if elapsed%3600==0 or remaining==0:
            shipping_windows.append({'elapsed_s':elapsed,
                **compact_shipping(forecast_shipping(p,s,remaining))})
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
                      'simulation_sources':simulation_sources(),**snapshot_provenance(snapshot),
                      'ending_shipping_constraints':forecast_shipping(p,s,0),
                      'shipping_constraints_by_window':shipping_windows,
                      'customer_departures':journal.departures,
                      'longest_eligible_transfer_waits':congestion,
                      'customer_shipments':s['shipped']-shipped-(s.get('business',{}).get('sales',{}).get('dealer_units',0)-initial_dealer),
                      'candidate_layout':s['layout'],'elapsed_sim_seconds':seconds,'shipments_in_forecast':s['shipped']-shipped,
                      'ending_finance':treasury.view(s) if s.get('enterprise_version') else None,
                      'conveyors':conveyors.view(p,s),
                      'full_buffers':full,'quality_history':s.get('quality_history',{}),
                      'recent_forecast_receipts':[r for r in s['business'].get('recent_shipments',[]) if r.get('time',r.get('at',0))>source_time]}


STATE = Path("/home/worker/factory-state")
WORK = Path("/workspace/deliverables/job-900001/automotive-factory")


def ensure_active(plant):
    identity = json.loads((Path("/run/factory-control")/"instance.json").read_text(encoding="utf-8-sig"))
    control = json.loads((Path("/run/factory-control")/"control.json").read_text(encoding="utf-8-sig"))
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
    import fcntl
    canonical=WORK/"automotive-plan.json"
    candidate=validate_plan(json.loads(proposal_bytes.decode("utf-8-sig")))
    receipt=WORK/"capacity-decision.json"
    with (STATE/"factory-capacity-submit.lock").open("a+b") as lock:
        lock.seek(0)
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:
            latest=get_snapshot(None)
            ensure_active(latest)
            require_live_parity(latest)
            require_live_parity(plant)
            if (source.read_bytes()!=proposal_bytes or canonical.read_bytes()!=baseline_bytes or
                latest["layout"]!=plant["layout"] or latest["revision"]!=plant["revision"] or
                digest(validate_plan(json.loads(baseline_bytes.decode("utf-8-sig"))))!=latest["layout"]):
                raise ValueError("Operating floor, operator controls or candidate changed; rerun using fresh files")
            investment=quote(latest,candidate)
            cost=investment["installed_cost"]["total_usd"]
            finance=investment["cash_after_purchase"]
            flow=evaluate_improvement(summary)
            improved=flow['improved']
            if not improved:
                decision="held_no_shipment_gain"
            # quote() has already applied this candidate's financing and charged
            # its capex on a private treasury, enforcing credit and cash reserves.
            # Comparing with PRE-financing spendable cash rejects valid funded
            # expansions even when the exact same plan passes the live treasury.
            elif (cost>ceiling or not finance["operating"]
                  or not summary["candidate_ending_operating"]):
                decision="held_cost_or_cash"
            else:
                decision="submitted_for_host_acceptance"
            proof=dict(**{k:v for k,v in summary.items() if k!='flow_improvement'},flow_improvement=flow,decision=decision,worker="windows-01",worker_turn=latest["worker"].get("turn"),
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
            fcntl.flock(lock,fcntl.LOCK_UN)


FORECAST_REPORT_MAX_CHARS = 8_000


def _report_fields(data, fields):
    """Select scalar evidence, bounding labels without changing numeric facts."""
    return {key:(value if not isinstance(value,str) or len(value)<=512
                 else value[:480]+' [full text in artifact]')
            for key,value in data.items() if key in fields and
            (value is None or type(value) in (str,int,float,bool))}


def _report_flow(flow):
    return _report_fields(flow, (
        'elapsed_sim_seconds','customer_units','target_customer_units_per_hour',
        'unmet_hourly_target_units','maximum_no_customer_gap_s',
        'minimum_rolling_15m_customer_units','minimum_rolling_hour_customer_units',
        'continuous_target_met'))


def forecast_report(result, full_result_file=None):
    """Bounded terminal evidence; complete immutable results remain on disk."""
    report = _report_fields(result, (
        'mode','recorded_time','recorded_layout','candidate_layout','candidate_file',
        'candidate_sha256','forecast_job_id','elapsed_sim_seconds','customer_shipments',
        'shipments_in_forecast','matched_baseline_shipments','forecast_shipment_delta',
        'snapshot_source_parity','snapshot_source_notice'))
    for key in ('simulation_sources','snapshot_simulation_sources'):
        if isinstance(result.get(key),dict):
            report[key]=_report_fields(result[key],('engine.py','production_schedule.py'))
    path=full_result_file or result.get('full_result_file') or result.get('result_file')
    if not path and result.get('forecast_job_id'):
        path=WORK/('forecast-job-'+result['forecast_job_id']+'.forecast.json')
    if path:report['full_result_file']=str(path)
    report['full_evidence']='Full artifact retains station inventories, production ledgers, departure traces, hourly SKU constraints and finance details. This terminal summary is not the full engineering record.'

    finance=result.get('ending_finance')
    if isinstance(finance,dict):
        report['ending_finance']=_report_fields(finance,(
            'as_of','currency','cash','available_to_spend','reserve','operating_payables',
            'debt_due','debt_principal','capital_spent','operating'))
    for key in ('ending_shipping_constraints','baseline_ending_shipping_constraints'):
        if key not in result:continue
        shipping=compact_shipping(result[key])
        report[key]=_report_fields(shipping,('available','reason','capacity','occupied',
            'reserved_inbound','reserved_output','free_slots','stock_per_sku','dealer_enabled'))
        rows=shipping.get('finished_stock',[])
        report[key]['finished_stock']=[_report_fields(row,('sku','outbound_on_hand',
            'outbound_dispatchable','open_customer_units','remaining_build_allocation',
            'next_matching_dealer_offer_in_s')) for row in rows[:6]]
        if len(rows)>6:report[key]['additional_finished_skus_in_artifact']=len(rows)-6
    verdict=result.get('matched_verdict')
    if isinstance(verdict,dict):
        report['matched_verdict']=_report_fields(verdict,(
            'decision','reason','baseline_customer_units','candidate_customer_units',
            'baseline_units','candidate_units','candidate_ending_operating','elapsed_sim_seconds',
            'start_sim_second','source_layout','candidate_layout','candidate_file','candidate_sha256',
            'quoted_capital_usd','ceiling_usd','checked_sim_second','worker_turn'))
        improvement=verdict.get('flow_improvement')
        if isinstance(improvement,dict):
            compact=_report_fields(improvement,('improved','criterion','continuity_horizon_required_s'))
            for side in ('baseline_flow','candidate_flow'):
                if isinstance(improvement.get(side),dict):compact[side]=_report_flow(improvement[side])
            report['matched_verdict']['flow_improvement']=compact
        duration=result.get('elapsed_sim_seconds')
        traces=verdict.get('customer_departures')
        if isinstance(traces,dict) and type(duration) is int and duration>0:
            windows=(duration+3599)//3600
            indices=list(range(windows)) if windows<=8 else [0,1,2,3,windows-4,windows-3,windows-2,windows-1]
            report['customer_shipments_by_window']=[{
                'start_s':hour*3600,'end_s':min((hour+1)*3600,duration),
                **{side:sum(qty for elapsed,qty in traces.get(side,[]) if hour*3600<elapsed<=min((hour+1)*3600,duration))
                   for side in ('baseline','candidate')}} for hour in indices]
            if windows>8:report['additional_hourly_windows_in_artifact']=windows-8
        report['ending_eligible_waits']={side:[_report_fields(row,('from','to','item','material','wait_s','sim_seconds'))
            for row in verdict.get(side,[])[:3]] for side in ('baseline_eligible_waits','candidate_eligible_waits')}
    activity=result.get('station_activity')
    if isinstance(activity,dict):
        full=result.get('full_buffers',{})
        report['station_summary']={'station_count':len(activity),
            'active_at_end':sum(bool(row.get('ending_recipe')) for row in activity.values()),
            'full_buffer_count':len(full),
            'full_buffers':dict(list(full.items())[:8])}
        report['completed_cycles_by_station']={name:{
            'baseline':result.get('baseline_station_activity',{}).get(name,{}).get('completed_cycles'),
            'candidate':row.get('completed_cycles')}
            for name,row in list(activity.items())[:24]}
        if len(activity)>24:report['station_summary']['additional_stations_in_artifact']=len(activity)-24

    # Drop optional detail by whole JSON fields, never truncate a JSON string.
    # Decision, provenance, measured flow, costs and ending capacity stay visible.
    def size():return len(json.dumps(report,indent=2,allow_nan=False))
    for field in ('completed_cycles_by_station','ending_eligible_waits',
                  'shipping_constraints_by_window','baseline_shipping_constraints_by_window'):
        if size()<=FORECAST_REPORT_MAX_CHARS:break
        if field in report:
            report.pop(field);report.setdefault('additional_sections_in_artifact',[]).append(field)
    for field in ('ending_shipping_constraints','baseline_ending_shipping_constraints'):
        if size()>FORECAST_REPORT_MAX_CHARS and field in report:
            rows=report[field].pop('finished_stock',[])
            report[field]['finished_skus_in_artifact']=len(rows)+report[field].pop('additional_finished_skus_in_artifact',0)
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

def forecast_seconds(args, parser):
    if args.seconds is not None and args.seconds_positional is not None:
        parser.error('Specify duration once: candidate.json --seconds 21600 OR candidate.json 21600')
    seconds = args.seconds if args.seconds is not None else args.seconds_positional
    seconds = 3600 if seconds is None else seconds
    if not 1 <= seconds <= 28800:
        parser.error('Choose 1..28800 simulated seconds')
    return seconds


def add_comparison(result, other, seconds, start):
    """Use the same matched evidence for foreground and durable CPU jobs."""
    result['baseline_station_activity']=other['station_activity']
    result['baseline_production_delta']=other['production_delta']
    result['baseline_ending_shipping_constraints']=other['ending_shipping_constraints']
    result['baseline_shipping_constraints_by_window']=other['shipping_constraints_by_window']
    result['matched_baseline_shipments']=other['shipments_in_forecast']
    result['forecast_shipment_delta']=result['shipments_in_forecast']-other['shipments_in_forecast']
    result['matched_verdict']={
        'baseline_customer_units':other['customer_shipments'],'candidate_customer_units':result['customer_shipments'],
        'customer_departures':{'baseline':other['customer_departures'],'candidate':result['customer_departures']},
        'baseline_units':other['shipments_in_forecast'],'candidate_units':result['shipments_in_forecast'],
        'candidate_ending_operating':(result['ending_finance'] or {}).get('operating'),
        'elapsed_sim_seconds':seconds,'start_sim_second':start,
        'candidate_eligible_waits':result['longest_eligible_transfer_waits'],
        'baseline_eligible_waits':other['longest_eligible_transfer_waits']}
    result['matched_verdict']['flow_improvement']=evaluate_improvement(result['matched_verdict'])
    return result

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('folder', type=Path, nargs='?', help='Candidate JSON file or folder containing automotive-plan.json')
    ap.add_argument('seconds_positional', nargs='?', type=int, help='Optional duration alias for --seconds')
    ap.add_argument('--snapshot', type=Path, help='JSON snapshot; defaults to current live plant')
    ap.add_argument('--baseline', type=Path, help='Recorded baseline directory (optional)')
    ap.add_argument('--full-output', action='store_true', help='Print full result; default prints compact decision evidence and saves the full forecast beside the candidate')
    ap.add_argument('--compare', action='store_true', help='Replay the same clock, inventory, orders and seed on both floors')
    ap.add_argument('--seconds', type=int)
    ap.add_argument('--commission-if-improved',action='store_true',help='Submit this saved Windows-01 candidate only after a matched customer and total shipment gain, fresh finance/hold checks, and an explicit cost ceiling')
    ap.add_argument('--max-capital-usd',type=float,help='Maximum acceptable simulated investment for conditional submission')
    jobs=ap.add_mutually_exclusive_group()
    jobs.add_argument('--status',metavar='JOB_ID',help='Observe an existing durable forecast; does not launch work')
    jobs.add_argument('--apply-job',metavar='JOB_ID',help='Explicitly submit a completed matched job through current hold, source, finance and layout guards')
    jobs.add_argument('--retry-job',metavar='JOB_ID',help='Explicitly retry a held/failed job from its unchanged frozen inputs')
    ap.add_argument('--new-forecast',action='store_true',help='Take a fresh snapshot instead of reusing an identical completed eight-hour comparison')
    args = ap.parse_args()
    if args.status or args.apply_job or args.retry_job:
        import forecast_jobs
        if args.folder or args.seconds is not None or args.seconds_positional is not None or args.snapshot or args.baseline or args.compare or args.commission_if_improved or args.new_forecast:
            ap.error('Job status/retry/apply takes a job ID only; apply also requires --max-capital-usd')
        if args.apply_job:
            if args.max_capital_usd is None or not math.isfinite(args.max_capital_usd) or args.max_capital_usd<0:ap.error('Explicit job apply requires a finite nonnegative --max-capital-usd')
            result=forecast_jobs.apply(args.apply_job,args.max_capital_usd)
        else:
            if args.max_capital_usd is not None:ap.error('A capital ceiling is only valid for --apply-job')
            result=forecast_jobs.status(args.status) if args.status else forecast_jobs.retry(args.retry_job)
        print(json.dumps(result,separators=(',',':'),allow_nan=False));return
    if args.folder is None:ap.error('Choose a candidate JSON or a job status/retry/apply action')
    args.seconds = forecast_seconds(args, ap)
    durable=args.compare and args.seconds>=28800 and not args.snapshot and not args.baseline
    if args.new_forecast and not durable:ap.error('--new-forecast is only valid for a live eight-hour matched job')
    if True: # This isolated Station worker has the same durable job capability.
        import forecast_jobs
        active=forecast_jobs.active_job()
        if active:
            print(json.dumps({**active,'status':'busy','note':'An owned forecast is already running. Poll its job ID; no second simulation was launched.'},separators=(',',':')));return
    submit=args.commission_if_improved
    if submit and (not args.compare or args.snapshot or args.baseline or args.max_capital_usd is None or
                   not math.isfinite(args.max_capital_usd) or args.max_capital_usd<0):
        ap.error("Conditional submission requires --compare, a fresh live snapshot, and a finite nonnegative --max-capital-usd")
    if not submit and args.max_capital_usd is not None:ap.error("Supply a ceiling with --commission-if-improved")
    if submit:
        source=args.folder.resolve(strict=True)
        if (source.parent!=WORK.resolve() or source.suffix.lower()!=".json" or
                source.name.lower() in ("automotive-plan.json","capacity-decision.json") or args.folder.is_symlink()):
            ap.error("Choose a saved scratch JSON inside Windows-01's automotive output folder")
        proposal_bytes=source.read_bytes()
        baseline_bytes=(WORK/"automotive-plan.json").read_bytes()

    snapshot=get_snapshot(args.snapshot)
    if args.snapshot is None:require_live_parity(snapshot)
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
    if durable:
        if not args.folder.is_file():ap.error('Durable live comparisons require a saved candidate JSON file')
        import forecast_jobs
        result=forecast_jobs.queue(args.folder,args.folder.read_bytes(),(WORK/'automotive-plan.json').read_bytes(),snapshot,args.seconds,fresh=args.new_forecast)
        if submit:result['commissioning']='Not applied. This job only analyzes; after it completes, review --status and explicitly use --apply-job with a chosen ceiling.'
        print(json.dumps(result,separators=(',',':'),allow_nan=False));return
    result=replay(candidate,baseline,snapshot,args.seconds)
    if args.folder.is_file():result.update(candidate_file=args.folder.name,candidate_sha256=hashlib.sha256(args.folder.read_bytes()).hexdigest())
    if args.compare:
        other=replay(baseline,baseline,snapshot,args.seconds)
        add_comparison(result,other,args.seconds,snapshot['time'])
        summary=result['matched_verdict']
        verdict=conditional_submit(source,proposal_bytes,snapshot,baseline_bytes,summary,args.max_capital_usd) if submit else summary
        result['matched_verdict']=verdict
    artifact = (args.folder if args.folder.is_file() else args.folder/'automotive-plan.json').with_suffix('.forecast.json')
    atomic_write(artifact,json.dumps(result,separators=(',',':'),allow_nan=False).encode())
    report = result if args.full_output else forecast_report(result,artifact)
    report['full_result_file'] = str(artifact)
    print(json.dumps(report,separators=(',',':'),allow_nan=False))

if __name__=='__main__':
    try:main()
    except (ValueError, OSError, KeyError) as exc:raise SystemExit(str(exc))
