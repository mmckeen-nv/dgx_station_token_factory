"""Read-only quote for a proposed automotive plan against one factory snapshot."""
import argparse
from collections import Counter
from copy import deepcopy
import json
import hashlib
import os
import tempfile
import sys
import urllib.request
from pathlib import Path

import enterprise
import station_capital
import treasury
import workforce
import engine
import business
from engine import validate_plan


def founding_catalog():
    """Existing scenario rules, available even before a live company exists."""
    return {
        "mode": "offline_founding_catalog", "currency": "USD",
        "station_catalog": station_capital.catalog(),
        "finance_limits": {
            "opening_cash": treasury.OPENING_CASH / 100,
            "opening_contributed_plant_assets": 0,
            "working_capital_reserve": treasury.RESERVE / 100,
            "reserve_also_includes": "Next loan installments",
            "loan_apr": treasury.APR,
            "total_credit_limit": treasury.CREDIT_LIMIT / 100,
            "founder_shares": treasury.FOUNDERS_SHARES,
            "maximum_total_shares": treasury.MAX_SHARES,
        },
        "finance_action_fields": {
            "loan": ["id", "kind=loan", "amount (whole USD)", "months"],
            "equity": ["id", "kind=issue_shares", "shares (whole count)"],
        },
        "scope": "Scenario planning allowances, not vendor quotations. A new company pays for all founding equipment; no plant, inventory or extra cash is contributed. Your saved plan supplies all design and financing choices. This command neither contacts nor changes the live factory.",
    }


def quote_founding(candidate):
    """Run exactly the host's no-state admission against an isolated new state."""
    plan = validate_plan(deepcopy(candidate))
    if not business.enabled(plan):
        raise ValueError("A founding company quote requires a mixed-model automotive plan")
    state = engine.initial(plan)
    state["plan"] = plan
    # These are the same operations as engine.main's `if not state` branch.
    # No migration/opening assets, simulation advance or persistence is used.
    enterprise.enable(plan, state, founding=True)
    finance = treasury.view(state)
    costs = state["last_capital_quote"]
    by_reason = Counter()
    for item in costs["items"]:
        by_reason[item["reason"]] += item["cost_usd"]
    return {
        "mode": "offline_founding_quote", "admission_passed": True,
        "factory_launched": False, "candidate_layout": engine.digest(plan),
        "simulation_sources": engine.simulation_sources(),
        "installed_cost": {"total_usd": costs["total_usd"], "by_reason_usd": dict(by_reason)},
        "station_count": len(plan["network"]["nodes"]),
        "recipe_count": len(plan["network"]["recipes"]),
        "finance_after_founding_purchase": {key: finance[key] for key in (
            "currency", "opening_cash", "opening_plant_assets", "cash", "available_to_spend",
            "reserve", "operating_payables", "debt_due", "debt_principal", "remaining_credit",
            "apr", "next_payment_at", "shares_outstanding", "authorized_shares",
            "founder_ownership", "capital_spent", "equity_raised", "operating")},
        "scope": "Local schema, recipe, geometry, paid physical storage and founding finance admission only. Uses engine.initial then enterprise.enable(founding=True) with your unchanged financing actions. No live API, commissioning, inventory, production or simulation time was changed. Passing does not prove throughput or solvency during future operation.",
    }


def operating_geometry(snapshot):
    # Preserve exact numeric types across JavaScript JSON proxies. Layout IDs
    # identify the accepted bytes/structure; 1.0 must not silently become 1.
    if snapshot.get("accepted_plan_json"):
        plan=json.loads(snapshot["accepted_plan_json"])
        if not isinstance(plan,dict):raise ValueError("Invalid exact accepted plan")
        return plan
    return snapshot.get("plan") or snapshot.get("accepted_plan") or {
        **snapshot.get("acceptedPolicy", {}), "floor": snapshot["floor"], "network": snapshot["network"]}


def quote(snapshot, plan):
    if not snapshot.get("enterprise_version"):
        raise ValueError("The captured plant predates the company finance rollout; obtain a fresh snapshot")
    # A read-only view and a private transaction isolate rejected and successful quotes alike.
    state = {**snapshot, "plan": operating_geometry(snapshot)}
    retained = {n["id"] for n in plan["network"]["nodes"]}
    if any(k not in retained and sum(v.values()) for k, v in state["stock"].items()):
        raise ValueError("Proposed layout removes a stocked station; drain the station first")
    result = enterprise.quote_candidate(state, plan)
    trial = {"time": state["time"], "treasury": state["treasury"]}
    treasury.commission(trial, plan, result["total_usd"])
    return {"mode": "read_only_quote", "source_layout": state["layout"], "sim_second": state["time"],
            "installed_cost": result, "physical_buffer_limits": station_capital.storage_limits(plan, state["storage_anchor"]),
            "cash_after_purchase": treasury.view(trial), "staffing": workforce.view(plan, state)}


def current(snapshot):
    if not snapshot.get("enterprise_version"):
        raise ValueError("Current snapshot predates the company finance rollout")
    plan = operating_geometry(snapshot)
    limits = station_capital.storage_limits(plan, snapshot["storage_anchor"])
    constrained = {n["id"]: {"operating_buffer": n["buffer"], "permitted_buffer": limits[n["id"]]}
                   for n in plan["network"]["nodes"] if n["buffer"] > limits[n["id"]]}
    return {"mode": "operating_company", "source_layout": snapshot["layout"], "sim_second": snapshot["time"],
            "installed_cost": snapshot["last_capital_quote"], "finance": snapshot["factoryFinance"],
            "physical_shortfalls": constrained, "station_prices": snapshot["stationPrices"],
            "staffing": snapshot["staffing"]}



def save_quote_artifact(result, path):
    """Publish the complete read-only observation, never a plan or purchase."""
    if path.is_symlink():raise ValueError('Quote artifact must not be a symbolic link: '+str(path))
    raw=json.dumps(result,indent=2,allow_nan=False).encode('utf-8')
    fd,name=tempfile.mkstemp(prefix=path.name+'.',suffix='.tmp',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as stream:stream.write(raw)
        os.replace(name,path)
    finally:
        Path(name).unlink(missing_ok=True)
    return hashlib.sha256(raw).hexdigest()


def quote_report(result, artifact, artifact_sha256):
    """Keep default native output parseable; all detail remains in the artifact."""
    def scalars(value):
        return {key:(item if not isinstance(item,str) or len(item)<=512 else item[:480]+' [full text in artifact]')
            for key,item in value.items() if item is None or type(item) in (str,int,float,bool)}
    report=scalars(result)
    report.update(full_result_file=str(artifact),full_result_sha256=artifact_sha256,
        full_evidence='Complete quote, equipment line items, physical capacity, financing and per-role payroll are saved in the artifact. This is a read-only quote, not an installed factory change.')
    for key in ('cash_after_purchase','finance','finance_after_founding_purchase'):
        if isinstance(result.get(key),dict):report[key]=scalars(result[key])
    costs=result.get('installed_cost')
    if isinstance(costs,dict):
        items=costs.get('items',[])
        report['installed_cost']=scalars(costs)
        if isinstance(items,list):
            report['installed_cost'].update(item_count=len(items),items=[scalars(row) for row in items[:12]])
            if len(items)>12:report['installed_cost']['additional_items_in_artifact']=len(items)-12
    for key in ('physical_buffer_limits','physical_shortfalls','station_prices'):
        if isinstance(result.get(key),dict):
            rows=list(result[key].items());report[key]=dict(rows[:32])
            if len(rows)>32:report[key+'_additional_entries_in_artifact']=len(rows)-32
    staff=result.get('staffing')
    if isinstance(staff,dict):
        rates=staff.get('labor_rates',[]);report['staffing']=scalars(staff)
        report['staffing']['labor_pool_count']=len(rates)
        report['staffing']['projected_weekly_wages_and_benefits_usd']=round(sum(row['weekly_fte']*40*row['hourly_cost'] for row in rates),2)
        report['staffing']['labor_rates']=[{k:v for k,v in scalars(row).items() if k in
            ('pool','role','staffed','hourly_cost','weekly_fte','crew_size','crew_count','relief')} for row in rates[:24]]
        if len(rates)>24:report['staffing']['additional_labor_pools_in_artifact']=len(rates)-24
        if isinstance(staff.get('lab'),dict):report['staffing']['lab']=staff['lab']
    def wrapped_size():
        stdout=json.dumps(report,separators=(',',':'),allow_nan=False)+'\r\n'
        return len(json.dumps({'output':json.dumps({'output':stdout,'exit_code':0}),'exit_code':0}).encode())
    # Remove optional *whole* sections only, with their explicit artifact pointer.
    # Total investment, financial position and overall payroll always remain.
    for parent,key in ((report.get('staffing',{}),'labor_rates'),(report,'station_prices'),
                       (report,'physical_buffer_limits'),(report.get('installed_cost',{}),'items')):
        if wrapped_size()<=9000:break
        if key in parent:
            if key=='items':
                parent['items']=[];parent['additional_items_in_artifact']=parent['item_count']
            else:parent.pop(key)
            report.setdefault('additional_sections_in_artifact',[]).append(key)
    if wrapped_size()>9000:raise ValueError('Quote summary exceeds native output budget; read complete quote at '+str(artifact))
    return report

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", nargs="?", type=Path, help="Proposed automotive-plan.json; omit to inspect the operating company")
    parser.add_argument("--snapshot", type=Path, help="Use a saved factory snapshot instead of the current native desktop feed")
    offline = parser.add_mutually_exclusive_group()
    offline.add_argument("--founding", action="store_true", help="Validate and price this saved initial company offline; no existing factory or live connection required")
    offline.add_argument("--catalog", action="store_true", help="Show existing station prices and founding finance limits offline; no candidate or live connection required")
    args = parser.parse_args(argv)
    if args.founding and (args.candidate is None or args.snapshot):
        parser.error("--founding requires a candidate JSON and cannot use --snapshot")
    if args.catalog and (args.candidate is not None or args.snapshot):
        parser.error("--catalog takes no candidate or --snapshot")
    try:
        if args.catalog or args.founding:
            result = founding_catalog() if args.catalog else quote_founding(json.loads(args.candidate.read_text(encoding="utf-8-sig")))
            print(json.dumps(result,separators=(",",":"),allow_nan=False))
            return 0
        if args.snapshot:
            state = json.loads(args.snapshot.read_text(encoding="utf-8-sig"))
        else:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open("http://__DGX_LOOPBACK__:8765/api/factory-live", timeout=10) as stream:
                state = json.load(stream)
        if args.candidate:
            candidate_bytes=args.candidate.read_bytes()
            plan = validate_plan(json.loads(candidate_bytes.decode("utf-8-sig")))
            result = quote(state, plan)
            result.update(candidate_file=args.candidate.name,candidate_sha256=hashlib.sha256(candidate_bytes).hexdigest(),candidate_layout=engine.digest(plan))
        else:
            result = current(state)
        artifact=(args.candidate.with_suffix('.quote.json') if args.candidate else Path.cwd()/'operating-company.quote.json').absolute()
        artifact_sha256=save_quote_artifact(result,artifact)
        print(json.dumps(quote_report(result,artifact,artifact_sha256),separators=(',',':'),allow_nan=False))
        return 0
    except (ValueError, KeyError, OSError, TypeError) as exc:
        print("QUOTE UNAVAILABLE:", exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
