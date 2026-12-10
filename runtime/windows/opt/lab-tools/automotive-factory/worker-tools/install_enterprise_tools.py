"""Install a content-addressed Windows-01 quote/check/forecast toolset from its maintenance CD."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path("C:/Swarm/tools/automotive-validator")
STATE = Path("C:/Swarm/state")
SRC = Path(__file__).parent
NAMES = ("conveyors", "engine", "business", "costs", "layout_rules", "vehicle_rules", "product_rules",
         "enterprise", "factory_market", "station_capital", "workforce", "treasury",
         "production_schedule", "vehicle_sales", "diagnose_flow", "place_station", "route_tiles", "quote_plan", "forecast_plan", "forecast_jobs", "flow_metrics", "check")


def replace(path, data):
    fd, temp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        if path.exists() and not os.access(path, os.W_OK):
            path.chmod(0o666)
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


def main():
    if json.loads((STATE/"instance.json").read_text(encoding="utf-8-sig"))["id"] != "windows-01":
        raise ValueError("Incorrect VM identity")
    c = json.loads((STATE/"control.json").read_text(encoding="utf-8-sig"))
    if not c["enabled"] or c["human_control"]:
        raise ValueError("Factory on operator hold")
    payload = {name + ".py": (SRC/(name + ".py")).read_bytes() for name in NAMES}
    hashes = {n:hashlib.sha256(data).hexdigest() for n, data in payload.items()}
    key = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()[:16]
    release = ROOT/"enterprise-tools"/key
    release.mkdir(parents=True, exist_ok=True)
    for n,data in payload.items():
        compile(data,n,"exec")
        replace(release/n,data)
    candidate = Path("C:/Swarm/work/windows-01/deliverables/job-000000/automotive-factory/automotive-plan.json")
    subprocess.run([sys.executable,str(release/"check.py"),str(candidate)],check=True,timeout=60)
    buy = ROOT/"enterprise-current.txt"
    replace(buy, key.encode("ascii"))
    bin_dir = Path(os.environ["LOCALAPPDATA"])/"hermes/bin"
    for name,cli in (("diagnose_flow","factory-diagnose"),("place_station","factory-place"),("check","factory-check"),("forecast_plan","factory-forecast"),("quote_plan","factory-quote")):
        launcher = ("import sys, runpy\nfrom pathlib import Path\n"
                    "root=Path(__file__).parent\n"
                    "version=(root/'enterprise-current.txt').read_text(encoding='ascii').strip()\n"
                    "code=root/'enterprise-tools'/version\nsys.path.insert(0,str(code))\n"
                    f"runpy.run_path(str(code/'{name}.py'),run_name='__main__')\n")
        path = ROOT/(name+".py")
        if path.is_file() and not path.with_suffix(".pre-enterprise.py").exists():
            shutil.copyfile(path,path.with_suffix(".pre-enterprise.py"))
        replace(path,launcher.encode())
        # Preserve existing wrappers that select this public Python entrypoint.
        wrapper=bin_dir/cli
        if cli=="factory-quote" or not wrapper.exists():
            replace(wrapper,('#!/usr/bin/env bash\nexec "'+Path(sys.executable).as_posix()+'" "'+path.as_posix()+'" "$@"\n').encode())
    replace(ROOT/"place.cmd",('@echo off\r\n"'+sys.executable+'" "'+str(ROOT/"place_station.py")+'" %*\r\n').encode())
    replace(ROOT/"quote.cmd",('@echo off\r\n"'+sys.executable+'" "'+str(ROOT/"quote_plan.py")+'" %*\r\n').encode())
    for cmd, script in (("diagnose","diagnose_flow"),("forecast","forecast_plan")):
        replace(ROOT/(cmd+".cmd"), ('@echo off\r\n"'+sys.executable+'" "'+str(ROOT/(script+".py"))+'" %*\r\n').encode())
    # Exercise the same public commands Hermes invokes against a single captured live
    # plant. Only a private snapshot copy advances during this one-second forecast.
    import urllib.request
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open("http://__DGX_LOOPBACK__:8765/api/factory-live", timeout=10) as stream:
        state = json.load(stream)
    accepted = json.loads(state["accepted_plan_json"]) if state.get("accepted_plan_json") else {**state["acceptedPolicy"], "floor":state["floor"], "network":state["network"]}
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        (tmp/"automotive-plan.json").write_text(json.dumps(accepted),encoding="utf-8")
        snapshot = tmp/"snapshot.json"
        snapshot.write_text(json.dumps(state),encoding="utf-8")
        def run(name, *args):
            result=subprocess.run([sys.executable,str(ROOT/name),*map(str,args)],capture_output=True,text=True,timeout=60)
            if result.returncode:
                raise RuntimeError(result.stderr[-500:] + result.stdout[-500:])
            return result.stdout
        checked=run("check.py",candidate).strip()
        placement=json.loads(run("place_station.py","--survey","--snapshot",snapshot))
        if placement.get("layout")!=state["layout"]:raise ValueError("Station placement survey read the wrong floor")
        diagnosis=json.loads(run("diagnose_flow.py","--snapshot",snapshot))
        review=json.loads(run("quote_plan.py","--snapshot",snapshot))
        replay=json.loads(run("forecast_plan.py",tmp,"--snapshot",snapshot,"--compare","--seconds","1"))
    receipt={"release":key,"files":hashes,"candidate_checked":checked,"guest_sim_second":state["time"],
             "layout":review["source_layout"],"placement_survey_stations":len(placement["tiles"]),"shortfalls":review["physical_shortfalls"],
             "cash_at_read":review["finance"]["cash"],"forecast_mode":replay["mode"],
             "forecast_seconds":replay["elapsed_sim_seconds"], "matched_delta":replay["forecast_shipment_delta"],
             "limiting_bounds":diagnosis["limiting_bounds"][:2]}
    replace(STATE/"factory-enterprise-tools.json",json.dumps(receipt).encode())


if __name__=="__main__":
    main()
