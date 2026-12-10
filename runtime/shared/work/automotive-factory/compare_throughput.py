"""Offline paired replay of the native simulator from a preserved worker state."""
import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch


def sha(value):
    return hashlib.sha256(value).hexdigest()


def fingerprint(value):
    return sha(json.dumps(value, sort_keys=True, separators=(',', ':')).encode())


def save(path, data):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, separators=(',', ':')))
    tmp.replace(path)


def station_changes(previous, current):
    def footprints(plan):
        result = {}
        for tile in plan['floor']['tiles']:
            w, h = tile['w'], tile['h']
            if tile.get('rotation', 0) in (90, 270):
                w, h = h, w
            result[tile['id']] = [tile['x'], tile['y'], w, h]
        return result
    old, new = footprints(previous), footprints(current)
    return [dict(id=station, previous=old.get(station), current=new.get(station))
            for station in sorted(old.keys() | new.keys()) if old.get(station) != new.get(station)]


def plan_changes(previous, current):
    """Report concrete engineering changes; omit regenerated coordinates and descriptions."""
    rows = []
    def scalar_fields(prefix, left, right):
        for key in sorted(left.keys() | right.keys()):
            a, b = left.get(key), right.get(key)
            if a == b:
                continue
            if isinstance(a, dict) or isinstance(b, dict):
                scalar_fields(prefix + key + '.', a or {}, b or {})
            elif all(isinstance(v, (int, float, str, type(None))) for v in (a, b)):
                rows.append(dict(field=prefix + key, previous=a, current=b))
    for flag in ('transporters','carrier_batch','carrier_speed_m_s','pull_batches'):
        a,b=previous.get(flag),current.get(flag)
        if a==b:continue
        if isinstance(a,dict) and isinstance(b,dict):
            scalar_fields(flag+'.',a,b)
        elif not isinstance(a,dict) and not isinstance(b,dict):
            rows.append(dict(field=flag,previous=a,current=b))
        else:
            scalar_fields(flag+'.',a if isinstance(a,dict) else {'default':a},
                          b if isinstance(b,dict) else {'default':b})
    for k in ('raw_materials','resources'):
        scalar_fields(k+'.',previous[k],current[k])
    for container,kind,fields in (('network','nodes',('shop','buffer','input_limits')),
                                  ('network','recipes',('node','time_s','resources','input','output','failure_probability')),
                                  ('floor','tiles',('x','y','w','h','rotation')),
                                  ('floor','buildings',('x','y','w','h'))):
        def project(p):
            return {v['id']:{k:v[k] for k in fields if k in v} for v in p[container].get(kind,[])}
        a,b=project(previous),project(current)
        for name in sorted(a.keys()|b.keys()):
            if name not in a or name not in b:
                rows.append(dict(field=kind+'.'+name,previous='present' if name in a else None,
                                 current='present' if name in b else None))
            else:
                scalar_fields(kind+'.'+name+'.',a[name],b[name])
    def routes(p):
        return {(r['from'],r['to'],r['item']):r['cells'] for r in p['floor']['routes']}
    a,b=routes(previous),routes(current)
    for key in sorted(a.keys() | b.keys()):
        if a.get(key)==b.get(key):continue
        def describe(path):
            return None if path is None else f'{len(path)} cells ({fingerprint(path)[:8]})'
        rows.append(dict(field='route.'+' → '.join(key),previous=describe(a.get(key)),current=describe(b.get(key))))
    return rows


def run_arm(engine, business, state, plan, seconds, layout_id, tape=None):
    start = state['time']
    original = state['shipped']
    initial_skus = state['business']['shipped_by_sku'].copy()
    incoming = []
    record_order = business.order
    native_tick = business.tick
    from collections import deque
    waiting = deque()
    delayed_units = 0
    schedule = {} if tape is None else {row['time']: row for row in tape}
    if not state.get('enterprise_version') and tape is not None and len(schedule) != len(tape):
        raise ValueError('Multiple generated orders in a single native tick')
    def observed(p, s, model, color, qty, source):
        order = record_order(p, s, model, color, qty, source)
        incoming.append(dict(time=s['time'], model=model, color=color, quantity=qty,
                             order_id=order['id'], due=order['due'], unit_price=order['unit_price']))
        return order
    def replay(p, s, season):
        # Preserve native operating-cost accounting. Feed the exact orders admitted
        # by the baseline, including their timestamps and denomination.
        b = s['business']
        rate = p['orders_per_shift']
        fraction = b['order_fraction'] + rate * s['controls']['demand'] / 100 * season / 28800
        try:
            p['orders_per_shift'] = 0
            b['order_fraction'] = 0
            native_tick(p, s, season)
        finally:
            p['orders_per_shift'] = rate
            b['order_fraction'] = fraction
        row = schedule.get(s['time'])
        nonlocal delayed_units
        if row:
            waiting.append(row)
        # An order enters external demand at its original timestamp. The native
        # 500-open-order admission limit can delay its appearance in this book.
        if waiting and len(b['open_orders']) < 500:
            offered = waiting.popleft()
            receipt = observed(p, s, offered['model'], offered['color'], offered['quantity'], 'generated')
            if receipt['id'] != offered['order_id'] or receipt['unit_price'] != offered['unit_price']:
                raise ValueError('Admitted SKU order identity diverged')
            if offered['time'] != s['time']:
                delayed_units += offered['quantity']
            receipt.update(created=offered['time'], due=offered['due'])
            b['order_fraction'] -= offered['quantity']
    series = []
    trip_stats = {}
    completed_jobs = {}
    if state.get('enterprise_version') and state['layout'] != layout_id:
        quote = engine.enterprise.quote_candidate(state, plan)
        engine.treasury.commission(state, plan, quote['total_usd'])
    state['layout'] = layout_id
    state['plan'] = plan
    retail=bool(state.get('enterprise_version'))
    first_lead=state['business'].get('sales',{}).get('lead_sequence')
    with patch.object(business, 'order', observed), patch.object(business, 'tick', native_tick if tape is None or retail else replay):
        remaining = seconds
        while remaining:
            # Native recent ledgers retain 360 seconds. Sample inside that window
            # so every completed move and operation is counted exactly once.
            dt = min(300, remaining)
            previous_time = state['time']
            engine.advance(plan, state, dt)
            for trip in state['recentTrips']:
                if trip['end_t'] <= previous_time: continue
                lane = trip['from']+' → '+trip['to']
                totals = trip_stats.setdefault(lane, dict(trips=0,units=0,carrier_seconds=0))
                totals['trips'] += 1
                totals['units'] += trip['qty']
                totals['carrier_seconds'] += trip['end_t'] - trip['t']
            for job in state['recentJobs']:
                if job['end_t'] <= previous_time: continue
                completed_jobs[job['node']] = completed_jobs.get(job['node'],0)+1
            remaining -= dt
            if not remaining or (seconds-remaining)%900==0:
                series.append(dict(elapsed_s=seconds-remaining, shipped_units=state['shipped']-original))
    pending_units = sum(row['quantity'] for row in waiting)
    if not retail and tape is not None and sum(row['quantity'] for row in incoming) + pending_units != sum(row['quantity'] for row in tape):
        raise ValueError('Customer order tape does not reconcile')
    by_sku = {key: qty-initial_skus.get(key, 0) for key, qty in state['business']['shipped_by_sku'].items()}
    total = state['shipped']-original
    if sum(by_sku.values()) != total:
        raise ValueError('Shipment receipts do not reconcile with shipped SKU totals')
    by_model = {model:sum(qty for key,qty in by_sku.items() if key.split(':')[0] == model) for model in business.MODELS}
    return dict(layout=state['layout'],shipped_units=total,vehicles_per_hour=total*3600/seconds,
                by_model=by_model,by_sku=by_sku,series=series,completed_moves_by_lane=trip_stats,completed_jobs_by_station=completed_jobs,ending_backlog=sum(r['remaining'] for r in state['business']['open_orders'])+pending_units,pending_admission_units=pending_units,
                delayed_admission_units=delayed_units,admitted_order_units=sum(row['quantity'] for row in incoming),retail_lead_sequence=state['business'].get('sales',{}).get('lead_sequence'),starting_lead_sequence=first_lead), incoming


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('capture',type=Path,help='Directory containing immutable state.json and runtime/ native source')
    source=parser.add_mutually_exclusive_group()
    source.add_argument('--candidate',type=Path,help='Worker-authored plan JSON before Node persistence')
    source.add_argument('--candidate-state',type=Path,help='Snapshot with the commissioned worker plan and live layout ID')
    parser.add_argument('--proposed',type=Path,
                        help='Publish proposed.json only when these active worker source bytes match the measured candidate')
    parser.add_argument('--publish',action='store_true',
                        help='Publish verified paired result when latest accepted transition still matches')
    parser.add_argument('--seconds',type=int,default=28800)
    args=parser.parse_args()
    if not 1 <= args.seconds <= 7*86400:
        parser.error('Horizon must be between one second and seven days')
    dst=args.capture.resolve()
    sys.path.insert(0,str(dst/'runtime'))
    import engine, business
    runtime_sha=fingerprint({f:sha((dst/'runtime'/f).read_bytes()) for f in
        ('engine.py','business.py','costs.py','layout_rules.py','vehicle_rules.py','product_rules.py','station_capital.py','treasury.py','workforce.py','enterprise.py','factory_market.py','production_schedule.py','vehicle_sales.py') if (dst/'runtime'/f).is_file()})
    raw=(dst/'state.json').read_bytes()
    state=json.loads(raw)
    plan=state['plan']
    # The native digest is computed before the Node persistence layer converts
    # integral floats to integers. Preserve the actual commissioned identifier.
    captured_time=state['time']
    while state['jobs'] or state['transit']:
        engine.advance(plan,state,6,start_new=False)
        if state['time']-captured_time>86400:
            raise ValueError('Unable to settle snapshot WIP')
    settled_bytes=json.dumps(state).encode()
    fixed=dict(snapshot_sha256=sha(raw),engine_sha256=runtime_sha,settled_state_sha256=sha(settled_bytes),
               horizon_s=args.seconds,start_sim_s=state['time'],seed=state['seed'],controls=state['controls'],
               previous_layout=state['layout'],settling_seconds=state['time']-captured_time,
               starting_backlog=sum(r['remaining'] for r in state['business']['open_orders']))
    cache=dst/f'baseline-flow-{args.seconds}-{runtime_sha[:12]}.json'
    if cache.exists():
        prior=json.loads(cache.read_bytes())
        if prior['inputs']!=fixed:
            raise ValueError('Cached baseline input fingerprint differs')
    else:
        arm,tape=run_arm(engine,business,json.loads(settled_bytes),plan,args.seconds,state['layout'])
        prior=dict(inputs=fixed,baseline=arm,tape=tape)
        save(cache,prior)
    if not args.candidate and not args.candidate_state:
        print(json.dumps(prior['baseline']|{'series':None}))
        return
    if args.candidate_state:
        evidence=args.candidate_state.read_bytes()
        worker_state=json.loads(evidence)
        if (worker_state.get('lastEdit') or {}).get('from') != state['layout']:
            raise ValueError('Successor is not the direct child of the captured baseline')
        if worker_state['lastEdit']['to']!=worker_state['layout']:
            raise ValueError('Commissioning record does not match accepted plan')
        candidate_id=worker_state['layout']
        candidate=engine.validate_plan(worker_state['plan'])
    else:
        evidence=args.candidate.read_bytes()
        candidate=engine.validate_plan(json.loads(evidence.decode('utf-8-sig')))
        candidate_id=engine.digest(candidate)
    if candidate_id==state['layout']:
        raise ValueError('Candidate and baseline are identical')
    if plan['orders_per_shift']!=candidate['orders_per_shift'] or plan.get('order_lead_s',86400)!=candidate.get('order_lead_s',86400):
        raise ValueError('Demand or order terms differ')
    old_environment=[(i,r['per_shift'],r['lead_s']) for i,r in plan['raw_materials'].items()]
    new_environment=[(i,r['per_shift'],r['lead_s']) for i,r in candidate['raw_materials'].items()]
    if old_environment!=new_environment:
        raise ValueError('Supplier availability, order of disruptions or lead times differ')
    buffers={n['id']:n['buffer'] for n in candidate['network']['nodes']}
    if any(sum(stock.values())>buffers.get(n,0) for n,stock in state['stock'].items()):
        raise ValueError('Existing stock cannot fit the proposed floor')
    arm,_=run_arm(engine,business,json.loads(settled_bytes),candidate,args.seconds,candidate_id,prior['tape'])
    baseline=prior['baseline'].copy()
    baseline.update(pending_admission_units=0,delayed_admission_units=0,admitted_order_units=sum(r['quantity'] for r in prior['tape']))
    if state.get('enterprise_version') and baseline['retail_lead_sequence']!=arm['retail_lead_sequence']:
        raise ValueError('Market arrival sequences diverged')
    delta=arm['shipped_units']-baseline['shipped_units']
    result=dict(schema_version=1,status='measured',kind='offline_matched_throughput',**fixed,
                current_layout=candidate_id,plan_changes=plan_changes(plan,candidate),station_changes=station_changes(plan,candidate),candidate_source_sha256=sha(evidence),demand_sha256=fingerprint(prior['tape']),
                generated_order_units=sum(r['quantity'] for r in prior['tape']),baseline=baseline,candidate=arm,
                delta_units=delta,delta_percent=100*delta/baseline['shipped_units'] if baseline['shipped_units'] else None,
                measured_at_utc=datetime.now(timezone.utc).isoformat())
    report=dst/f'comparison-{candidate_id}-{args.seconds}.json'
    save(report,result)
    if args.proposed:
        if not args.candidate or args.proposed.name != 'automotive-plan-successor.json':
            raise ValueError('Proposed report requires the worker successor source')
        if sha(args.proposed.read_bytes()) != result['candidate_source_sha256']:
            raise ValueError('Successor source changed since measurement; skipping publication.')
        live=json.loads((dst.parent.parent/'live-state.json').read_bytes())
        if live['layout'] != state['layout']:
            raise ValueError('Accepted baseline changed since measurement; skipping proposed publication.')
        save(dst.parent/'proposed.json',result)
    if args.publish:
        service=dst.parent.parent
        accepted=json.loads((service/'live-state.json').read_bytes())
        transition=accepted.get('lastEdit') or {}
        if (transition.get('from'),transition.get('to'),accepted['layout']) != (state['layout'],candidate_id,candidate_id):
            raise ValueError('Comparison archived. Live accepted transition has changed; skipping publication.')
        save(dst.parent/'latest.json',result)
    print(report)


if __name__=='__main__':
    main()
