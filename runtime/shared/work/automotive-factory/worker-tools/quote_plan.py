"""Read-only quote for a proposed automotive plan against one factory snapshot."""
import argparse
import json
import sys
import urllib.request
from pathlib import Path

import enterprise
import station_capital
import treasury
import workforce
from engine import validate_plan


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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", nargs="?", type=Path, help="Proposed automotive-plan.json; omit to inspect the operating company")
    parser.add_argument("--snapshot", type=Path, help="Use a saved factory snapshot instead of the current native desktop feed")
    args = parser.parse_args()
    try:
        if args.snapshot:
            state = json.loads(args.snapshot.read_text(encoding="utf-8-sig"))
        else:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open("http://__DGX_LOOPBACK__:8765/api/factory-live", timeout=10) as stream:
                state = json.load(stream)
        if args.candidate:
            plan = validate_plan(json.loads(args.candidate.read_text(encoding="utf-8-sig")))
            result = quote(state, plan)
        else:
            result = current(state)
        print(json.dumps(result, indent=2))
    except (ValueError, KeyError, OSError, TypeError) as exc:
        print("QUOTE UNAVAILABLE:", exc, file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
