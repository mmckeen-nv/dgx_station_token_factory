"""Read a bounded, host-authored matched replay for the current accepted edit."""
import json
import math
import re
from pathlib import Path

SIDECAR = Path(__file__).resolve().parent / 'comparisons' / 'latest.json'
MODELS = ('Car','Truck','Van')

def integer(value):
    return type(value) is int and value >= 0

def number(value):
    return type(value) in (int,float) and math.isfinite(value)

def read_comparison(state, path=None, *, proposed_sha=None, last_trial=False):
    edit=state.get('lastEdit') or {}
    prospective = last_trial or bool(proposed_sha)
    source = path if path is not None else (SIDECAR.with_name('proposed.json') if prospective else SIDECAR)
    if not prospective and (edit.get('to')!=state.get('layout') or edit.get('from')==edit.get('to')):
        return None
    try:
        if source.is_symlink():
            return None
        with source.open('rb') as f:
            raw=f.read(96*1024+1)
        if len(raw)>96*1024:
            return None
        report=json.loads(raw)
        if prospective:
            fingerprint = report.get('candidate_source_sha256', '')
            if not isinstance(fingerprint,str) or not re.fullmatch('[a-f0-9]{64}',fingerprint):
                return None
            if (proposed_sha and fingerprint != proposed_sha) or report.get('current_layout') == state['layout']:
                return None
            edit = {'from': state['layout'], 'to': report.get('current_layout')}
        if (report.get('schema_version')!=1 or report.get('status')!='measured'
            or report.get('kind')!='offline_matched_throughput'
            or report.get('previous_layout')!=edit.get('from') or report.get('current_layout')!=edit.get('to')):
            return None
        if not all(re.fullmatch(r'[0-9a-f]{12}',report[k]) for k in ('previous_layout','current_layout')):
            return None
        digests={k:report[k] for k in ('snapshot_sha256','engine_sha256','demand_sha256')}
        if not all(isinstance(v,str) and re.fullmatch('[a-f0-9]{64}',v) for v in digests.values()):
            return None
        horizon=report['horizon_s']
        if not integer(horizon) or not horizon or not integer(report['start_sim_s']):
            return None
        paired={}
        for key in ('baseline','candidate'):
            result=report[key]
            n=result['shipped_units'];rate=result['vehicles_per_hour'];model=result['by_model']
            if not integer(n) or not number(rate) or rate<0 or abs(rate-n*3600/horizon)>.06:
                return None
            if not isinstance(model,dict) or not set(model)<=set(MODELS) or not all(integer(v) for v in model.values()) or sum(model.values())!=n:
                return None
            paired[key]={'shipped_units':n,'vehicles_per_hour':rate,'by_model':model}
            lanes = result.get('completed_moves_by_lane')
            if isinstance(lanes,dict) and len(lanes)<=256:
                paired[key]['carrier_seconds_by_lane'] = {lane:round(m['carrier_seconds'],1)
                    for lane,m in lanes.items() if isinstance(lane,str) and len(lane)<=160
                    and isinstance(m,dict) and number(m.get('carrier_seconds')) and m['carrier_seconds']>=0}
            for metric in ('admitted_order_units','delayed_admission_units','pending_admission_units'):
                if integer(result.get(metric)):
                    paired[key][metric] = result[metric]
        previous=paired['baseline']['shipped_units']
        delta=paired['candidate']['shipped_units']-previous
        pct=report['delta_percent']
        if report['delta_units']!=delta or (previous and (not number(pct) or abs(pct-100*delta/previous)>.11)) or (not previous and pct is not None):
            return None
        controls=report.get('controls',{})
        if not isinstance(controls,dict):
            return None
        safe_controls={k:v for k,v in controls.items() if k in ('demand','supply','absence','material') and (number(v) or isinstance(v,str) and len(v)<100)}
        optional={'candidate_source_sha256':fingerprint} if prospective else {}
        def footprint(value):
            return value is None or (isinstance(value, list) and len(value) == 4
                and all(integer(v) and v <= 512 for v in value) and min(value[2:]) > 0)
        if isinstance(report.get('station_changes'), list):
            optional['station_changes'] = [
                {key: row[key] for key in ('id', 'previous', 'current')}
                for row in report['station_changes'][:128]
                if isinstance(row, dict) and isinstance(row.get('id'), str) and len(row['id']) <= 128
                and all(k in row and footprint(row[k]) for k in ('previous', 'current'))
                and row['previous'] != row['current']]
        if isinstance(report.get('plan_changes'),list):
            def scalar(v):
                return v is None or isinstance(v,bool) or number(v) or isinstance(v,str) and len(v)<=500
            changes=[{k:row[k] for k in ('field','previous','current')}
                     for row in report['plan_changes'][:96]
                     if isinstance(row,dict) and isinstance(row.get('field'),str) and 0<len(row['field'])<=240
                     and all(k in row and scalar(row[k]) for k in ('previous','current'))]
            optional['plan_changes']=changes
        return {**optional,**{k:report[k] for k in ('schema_version','kind','status','previous_layout','current_layout','horizon_s','start_sim_s')},
                **paired,**digests,'delta_units':delta,'delta_percent':pct,'controls':safe_controls,
                'measured_at_utc':str(report['measured_at_utc'])[:80]}
    except (ValueError,TypeError,KeyError,OSError,AttributeError):
        return None


def checked_departures(summary, series):
    """Require all dated quantities to reconcile exactly to their measured arm."""
    if not isinstance(series, dict) or set(series) != {"baseline","candidate"}:
        return None
    horizon = summary['elapsed_sim_seconds']
    for arm, events in series.items():
        previous = total = 0
        if not isinstance(events, list) or len(events) > horizon:
            return None
        for event in events:
            if not isinstance(event,list) or len(event) != 2:
                return None
            t, qty = event
            if not integer(t) or not previous < t <= horizon or not integer(qty) or not qty:
                return None
            previous, total = t, total + qty
        if total != summary[arm + "_customer_units"]:
            return None
    return series


def attach_reproduced_series(summary):
    if "customer_departures" in summary:
        return
    # This bounded sidecar is produced outside the worker workspace from the
    # exact original capture and candidate; current worker output can rotate.
    path = SIDECAR.with_name("accepted-departures.json")
    try:
        if path.is_symlink():
            return
        with path.open("rb") as f:
            data=f.read(1024*1024+1)
        if len(data)>1024*1024:
            return
        evidence=json.loads(data)
        fields=("candidate_sha256","matched_snapshot_sha256","source_layout","candidate_layout",
                "elapsed_sim_seconds","start_sim_second","baseline_customer_units","candidate_customer_units")
        if all(evidence[k]==summary[k] for k in fields):
            series=checked_departures(summary,evidence.get("customer_departures"))
            if series is not None:
                summary["customer_departures"]=series
    except (KeyError, ValueError, TypeError, OSError):
        return


def accepted_worker_replay(state, folder):
    """Bind one worker forecast to the operating edit and retain it until that edit changes."""
    import hashlib
    from engine import digest, validate_plan

    edit = state.get('lastEdit') or {}
    charge = state.get('last_capital_quote') or {}
    pair = (edit.get('from'),edit.get('to'),edit.get('time'))
    if pair[1] != state.get('layout') or charge.get('at') != pair[2] or None in pair:
        state.pop('_accepted_capacity_replay',None)
        return None
    cached = state.get('_accepted_capacity_replay',{})
    if ((cached.get('source_layout'),cached.get('candidate_layout'),cached.get('commissioned_at')) == pair
            and cached.get('paid_usd') == charge.get('total_usd')):
        attach_reproduced_series(cached)
        return cached
    state.pop('_accepted_capacity_replay',None)
    if folder is None:
        return None

    def bounded(path, limit):
        if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
            raise ValueError('Missing, unsafe or oversized source')
        with path.open('rb') as stream:
            data=stream.read(limit+1)
        if len(data)>limit:raise ValueError('Oversized source')
        return data

    try:
        folder=Path(folder)
        record=json.loads(bounded(folder/'capacity-decision.json',1024*1024))
        if (record['worker']!='windows-01' or record['decision']!='submitted_for_host_acceptance'
                or (record['source_layout'],record['candidate_layout'])!=pair[:2]
                or record['quoted_capital_usd']!=charge['total_usd']
                or record['matched_snapshot_file']!='capacity-decision-snapshot.json'):
            return None
        for k in ('worker_turn','start_sim_second','elapsed_sim_seconds','checked_sim_second','baseline_customer_units','candidate_customer_units'):
            if not integer(record[k]):return None
        if not (0 < record['elapsed_sim_seconds']<=28800 and record['start_sim_second']<=record['checked_sim_second']<=pair[2]):
            return None
        name=record['candidate_file']
        if not isinstance(name,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_. -]{0,245}\.json',name):
            return None
        raw=bounded(folder/name,8*1024*1024)
        capture=bounded(folder/record['matched_snapshot_file'],8*1024*1024)
        if (hashlib.sha256(raw).hexdigest()!=record['candidate_sha256']
                or hashlib.sha256(capture).hexdigest()!=record['matched_snapshot_sha256']):
            return None
        source=json.loads(capture)
        if ((source['layout'],source['time'])!=(pair[0],record['start_sim_second'])
                or digest(validate_plan(json.loads(raw.decode('utf-8-sig'))))!=pair[1]):
            return None
        summary={k:record[k] for k in ('worker_turn','candidate_file','candidate_sha256','matched_snapshot_sha256',
                 'source_layout','candidate_layout','elapsed_sim_seconds','start_sim_second','baseline_customer_units','candidate_customer_units')}
        summary.update(commissioned_at=pair[2],paid_usd=charge['total_usd'])
        series=checked_departures(summary,record.get("customer_departures"))
        if series is not None:
            summary["customer_departures"]=series
        else:
            attach_reproduced_series(summary)
        state['_accepted_capacity_replay']=summary
        return summary
    except (OSError,ValueError,KeyError,IndexError,TypeError):
        return None
