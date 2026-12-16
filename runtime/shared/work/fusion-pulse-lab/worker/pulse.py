"""Ubuntu-05's bounded CPU experiment tool. The worker supplies every shot proposal and decision."""
import argparse
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import sqlite3
import tempfile
import time
import uuid

ROOT = Path.home() / "workloads"
TOOLS = ROOT / "fusion-pulse-lab"
STATE = TOOLS / "worker-state"
OUT = ROOT / "deliverables/fusion-pulse"
PYTHON = TOOLS / "runtime/venv/bin/python"
LATEST = OUT / "latest.json"
STAGED = STATE / "completed.json"
JOB = STATE / "job.json"
KNOBS = ("gaussian_location", "gaussian_width")


def utc():
    return datetime.now(timezone.utc).isoformat()


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def put(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent,delete=False,encoding="utf-8") as stream:
        try:
            json.dump(value, stream, separators=(",",":"), allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            Path(stream.name).unlink(missing_ok=True)
            raise
    os.replace(stream.name,path)


def ensure_active():
    if any((ROOT/name).exists() for name in ("STOP","DRAIN","HUMAN_CONTROL")):
        raise ValueError("Experiment held by operator")


@contextmanager
def lock():
    STATE.mkdir(parents=True,exist_ok=True)
    with (STATE/"experiment.lock").open("a+") as handle:
        try:
            fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("A pair is running. Use pulse.py status")
        yield handle


def text_field(obj, key, limit=1500):
    value=obj.get(key)
    if not isinstance(value,str) or not 12<=len(value.strip())<=limit:
        raise ValueError(f"Supply a substantive {key} (12–{limit} characters)")
    return value.strip()


def number(obj,key,lo,hi):
    value=obj.get(key)
    if type(value) not in (float,int) or not lo<=value<=hi:
        raise ValueError(f"{key} must be numeric in [{lo}, {hi}]")
    return value


def latest():
    reference=ROOT/"reference/matched-pair.json"
    return load(LATEST) if LATEST.exists() else (load(reference) if reference.is_file() else {})


def check_pulse_parent(parent, arm):
    # The short-pulse tools rescale a circular geometry with an explicit heat
    # shutoff. EQDSK burns carry a time-varying geometry and no cooldown trace.
    source=parent.get("arms",{}).get(arm,{})
    if (parent.get("experiment")=="burn" or
        source.get("config",{}).get("geometry",{}).get("model_name")!="circular" or
        not parent.get("units") or "pulse_s" not in parent.get("proposal",{})):
        raise ValueError("This comparison requires a measured circular pulse with cooldown. For the shaped equilibrium use a burn proposal with its chamber, field or gap controls.")


def prepare(spec):
    if not isinstance(spec,dict):
        raise ValueError("Proposal must be a JSON object")
    expected={"parent_pair_id","hypothesis","rationale","baseline","candidate","heating_MW","pulse_s","observe_s"}
    if 'reactor' in spec or 'burn' in spec:
        from exhaust import validate
        kind = 'burn' if 'burn' in spec else 'reactor'
        if kind == 'burn':
            from burn import validate
            if latest().get('confirmation_passed'):
                raise ValueError('Ten-minute design confirmation is complete. Preserve the accepted comparison and await the next commission.')
        if set(spec)!={'parent_pair_id','hypothesis','rationale',kind}:raise ValueError('Use parent_pair_id, hypothesis, rationale, reactor')
        if not latest() or spec['parent_pair_id']!=latest()['pair_id']:raise ValueError('Require latest parent')
        if kind=='reactor':check_pulse_parent(latest(),'baseline')
        validate(spec[kind])
        if kind=='burn':
            from burn import plan
            plan(latest(),spec[kind])
        for key in ('hypothesis','rationale'):text_field(spec,key)
        job=load(ROOT/'status.json')
        return dict(pair_id=utc()[:10]+"-"+uuid.uuid4().hex[:12],parent_pair_id=spec['parent_pair_id'],
                    turn=job['turn'],session=job.get('session'),submitted_utc=utc(),proposal=spec)
    if 'field' in spec or 'wall' in spec:
        kind='wall' if 'wall' in spec else 'field'
        expected={'parent_pair_id','hypothesis','rationale',kind}
        if set(spec)!=expected:raise ValueError("Field proposal keys: "+", ".join(sorted(expected)))
        parent=latest()
        if not parent or spec['parent_pair_id']!=parent['pair_id']:raise ValueError("Require latest published parent")
        for key in ('hypothesis','rationale'):text_field(spec,key)
        check_pulse_parent(parent,'candidate')
        field=spec[kind]
        if set(field)!={'baseline','candidate'}:raise ValueError("Supply baseline and candidate fields")
        for arm in field.values():
            if kind=='wall':
                if set(arm)!={'inboard_mm','outboard_mm','vertical_mm'}:raise ValueError("Use inboard_mm, outboard_mm, vertical_mm")
                for key in arm:number(arm,key,1,120)
                continue
            if set(arm)!={'B_T','I_MA'}:raise ValueError("Field controls are B_T and I_MA")
            number(arm,'B_T',0.5,8.0)
            number(arm,'I_MA',0.25,18.)
        if kind=='wall' and any(n!=10 for n in field['baseline'].values()):
            raise ValueError("The reference has a uniform 10 mm first-wall gap")
        if sum(field['baseline'][k]!=field['candidate'][k] for k in field['baseline'])!=1:
            raise ValueError("Change one magnetic control")
        if field==parent.get('proposal',{}).get(kind):raise ValueError("Choose a new field contrast")
        job=load(ROOT/'status.json')
        return dict(pair_id=utc()[:10]+"-"+uuid.uuid4().hex[:12],parent_pair_id=parent['pair_id'],
                    turn=job['turn'],session=job.get('session'),submitted_utc=utc(),proposal=spec)
    if set(spec)!=expected:raise ValueError("Use exactly these proposal fields: "+", ".join(sorted(expected)))
    parent=latest()
    if "parent_pair_id" not in spec or spec["parent_pair_id"]!=parent.get("pair_id"):
        raise ValueError("Use the latest completed pair as parent, or null for the first")
    text_field(spec,"hypothesis")
    text_field(spec,"rationale")
    base=spec.get("baseline",{})
    cand=spec.get("candidate",{})
    if set(base)!=set(KNOBS) or set(cand)!=set(KNOBS):
        raise ValueError("Both baseline and candidate require gaussian_location and gaussian_width")
    for arm in (base,cand):
        number(arm,"gaussian_location",0.0,0.9)
        number(arm,"gaussian_width",0.06,0.45)
    changes=[k for k in KNOBS if base[k]!=cand[k]]
    if len(changes)!=1:
        raise ValueError("Change exactly one deposition parameter")
    number(spec,"heating_MW",5,100)
    number(spec,"pulse_s",0.4,2.0)
    number(spec,"observe_s",0.8,4.0)
    if spec["observe_s"]<=spec["pulse_s"]+0.19:
        raise ValueError("Observe at least 0.2 s after heating ceases")
    if parent and 'baseline' in parent['proposal'] and any((test==base and other==cand) or (test==cand and other==base)
                      for test,other in [(parent['proposal']['baseline'],parent['proposal']['candidate'])]):
        raise ValueError("Choose a new condition beyond the immediately preceding pair")
    job=load(ROOT/"status.json")
    return dict(pair_id=utc()[:10]+"-"+uuid.uuid4().hex[:12],parent_pair_id=parent.get("pair_id"),
                turn=job["turn"],session=job.get("session"),submitted_utc=utc(),proposal=spec)


def solve_arm(spec, which, dt, n_rho):
    import numpy as np
    import torax
    from torax.examples.basic_config import CONFIG

    config=deepcopy(CONFIG)
    end,pulse,peak=spec["observe_s"],spec["pulse_s"],spec["heating_MW"]*1e6
    power={0.:0.,pulse*.1:peak,pulse*.9:peak,pulse:0.,end:0.}
    # One explicit auxiliary source. Collisional exchange transfers energy between species.
    config["sources"]={"generic_heat":{**spec[which],"P_total":power},"ei_exchange":{}}
    config["geometry"].update(n_rho=n_rho)
    config["numerics"].update(evolve_current=False,evolve_density=False,evolve_ion_heat=True,evolve_electron_heat=True)
    config["time_step_calculator"]=dict(calculator_type="fixed",dt=dt,t_final=end)
    return solve_config(config,end)


def solve_config(config,end):
    import numpy as np
    import torax
    model=torax.ToraxConfig.from_dict(config)
    history=torax.run_simulation(model,progress_bar=False)
    if history.sim_error!=torax.SimError.NO_ERROR:
        raise ValueError("TORAX stopped: "+history.sim_error.name)
    ds=history.simulation_output_to_xr()
    def vector(path):
        a=np.asarray(ds[path].values,dtype=float)
        if not np.all(np.isfinite(a)):raise ValueError("Nonfinite TORAX field "+path)
        return a
    t=vector("time");rho=vector("rho_norm")
    if (not np.all(np.diff(t)>0) or len(t)<5 or abs(t[-1]-end)>1e-5 or
            not np.all(np.diff(rho)>0) or abs(rho[0])>1e-6 or abs(rho[-1]-1)>1e-6):
        raise ValueError("Unexpected simulation coordinate grid")
    W=vector("scalars/W_thermal_total")/1e6
    P=vector("scalars/P_generic_heat_total")/1e6
    Psol=vector("scalars/P_SOL_total")/1e6
    te=vector("profiles/T_e");ti=vector("profiles/T_i")
    if (te.shape!=(len(t),len(rho)) or ti.shape!=te.shape or np.min(ti)<0 or np.min(te)<0 or
            min(W)<=0 or min(P)<-1e-5):
        raise ValueError("Nonphysical profile or unexpected dimensions")
    def integral(a):
        return np.r_[0.,np.cumsum(np.diff(t)*.5*(a[:-1]+a[1:]))]
    H=integral(P);loss=integral(Psol);dw=W-W[0]
    extra = {}
    if 'fusion' in config['sources']:
        extra = dict(fusion_MW=(vector('scalars/P_fusion')/1e6).tolist(),alpha_MW=(vector('scalars/P_alpha_total')/1e6).tolist())
    return dict(**extra,t_s=t.tolist(),rho_norm=rho.tolist(),te_keV=te.tolist(),ti_keV=ti.tolist(),
                thermal_energy_MJ=W.tolist(),heating_MW=P.tolist(),injected_MJ=H.tolist(),
                sol_power_MW=Psol.tolist(),sol_energy_MJ=loss.tolist(),delta_stored_MJ=dw.tolist(),
                budget_residual_MJ=(H-dw-loss).tolist(),config=config,
                config_sha256=hashlib.sha256(json.dumps(config,sort_keys=True).encode()).hexdigest())


def compute_field(job):
    sys.path.insert(0,str(TOOLS/'presentation'))
    from orbits import simulate, STEPS
    parent=latest()
    if parent['pair_id']!=job['parent_pair_id']:raise ValueError("Parent changed")
    source=parent['arms']['candidate']
    kind='wall' if 'wall' in job['proposal'] else 'field'
    field=job['proposal'][kind]
    knob=next(k for k in field['baseline'] if field['baseline'][k]!=field['candidate'][k])
    # The same completed TORAX pulse supplies launch temperatures for both orbit runs.
    out={**job,'schema':'fusion-pulse/v1','worker':'ubuntu-05','experiment':'wall_design' if kind=='wall' else 'confinement',
         'completed_utc':utc(),'solver':parent['solver'],'units':parent['units'],
         'heat_reference':parent.get('heat_reference',parent['pair_id']),
         'proposal':{**job['proposal'],'pulse_s':parent['proposal']['pulse_s']},
         'hypothesis':job['proposal']['hypothesis'],'change':{'parameter':knob,**{n:v[knob] for n,v in field.items()}},
         'arms':{'baseline':source,'candidate':source},
         'limitations':['Fixed parent heat profiles. Circular test-particle boundary; no collisions or self-consistent field evolution.']}
    start=time.monotonic()
    for name in ('baseline','candidate'):
        ensure_active()
        if kind=='wall' and name=='candidate':
            out['arms'][name]=out['arms']['baseline']
            continue
        cfg=deepcopy(source['config'])
        if kind=='field':
            cfg['geometry']['B_0']=field[name]['B_T']
            cfg['profile_conditions']['I_p']=field[name]['I_MA']*1e6
        out['arms'][name]=solve_config(cfg,cfg['time_step_calculator']['t_final'])
    out['core_solve']='matched_fields' if kind=='field' else 'shared_wall_reference'
    out['solver']={**parent['solver'],'wall_seconds':round(time.monotonic()-start,3)}
    out['limitations'][0]='Prescribed core transport. Wall geometry does not feed back into core heat transport. Collisionless test ions in an approximate axisymmetric magnetic field.'
    def statuses(data):
        return {name:[('escaped' if tr['escaped'] else 'retained') for tr in arm['tracks']]
                for name,arm in data['arms'].items()}
    ensure_active()
    runs=simulate(out)
    ensure_active()
    fine=simulate(out,steps=STEPS*2)
    result=statuses(fine)
    out['orbits']=fine
    out['orbit_outcome']={k:v.count('retained') for k,v in result.items()}
    out['orbit_outcome'].update(total=len(result['baseline']),duration_us=fine['duration_us'],ions=result)
    out['orbit_refinement']={'statuses_agree':statuses(runs)==result,'coarse_steps':STEPS,'fine_steps':STEPS*2}
    wb,wc=(out['arms'][name]['thermal_energy_MJ'][-1] for name in ('baseline','candidate'))
    out['outcome']={'metric':'thermal_energy_MJ','baseline':wb,'candidate':wc,'delta':wc-wb,'at_s':source['t_s'][-1]}
    if kind=='wall':
        out['wall_impacts']={k:[dict(ion=i+1,**tr['exit']) for i,tr in enumerate(a['tracks']) if tr['escaped']]
                             for k,a in fine['arms'].items()}
        out['orbit_outcome']['wall_hits']={k:len(v) for k,v in out['wall_impacts'].items()}
        out['orbit_outcome']['strike_measurements']={k:[{f:e[f] for f in ('ion','time_us','impact_keV','from_normal_deg','W_atoms_per_incident_D')} for e in hits] for k,hits in out['wall_impacts'].items()}
    from bisect import bisect_left
    out['energy_budget']={}
    for label,arm in out['arms'].items():
        pulse=out['proposal']['pulse_s']; times=arm['t_s']; values=arm['thermal_energy_MJ']
        i=min(len(times)-1,max(1,bisect_left(times,pulse)))
        fraction=(pulse-times[i-1])/(times[i]-times[i-1])
        at_off=values[i-1]+fraction*(values[i]-values[i-1])
        out['energy_budget'][label]=dict(input_MJ=arm['injected_MJ'][-1],initial_MJ=values[0],shutoff_MJ=at_off,
                                        final_MJ=values[-1],cooldown_loss_MJ=at_off-values[-1],
                                        mean_cooldown_loss_MW=(at_off-values[-1])/(times[-1]-pulse))
    put(STAGED,out)
    put(JOB,{**job,'status':'awaiting_worker_interpretation','outcome':out['orbit_outcome'],'refinement':out['orbit_refinement'],'energy_budget':out['energy_budget']})


def compute_reactor(job):
    from exhaust import CLASSIC,solve
    from copy import deepcopy
    parent=latest()
    if parent['pair_id']!=job['parent_pair_id']:raise ValueError('Parent changed')
    arms={};targets={}; start=time.monotonic()
    designs={'baseline':CLASSIC,'candidate':job['proposal']['reactor']}
    for label,design in designs.items():
        ensure_active()
        cfg=deepcopy(parent['arms']['baseline']['config'])
        cfg['geometry'].update(R_major=design['major_m'],a_minor=design['minor_m'],B_0=design['field_T'])
        cfg['profile_conditions']['I_p']=design['current_MA']*1e6
        arm=solve_config(cfg,cfg['time_step_calculator']['t_final'])
        arms[label]=arm
        coarse=solve(arm,design)
        targets[label]=solve(arm,design,depth=32,bins=96)
        targets[label]['peak_grid_difference_C']=targets[label]['summary']['peak_surface_C']-coarse['summary']['peak_surface_C']
    b,c=(arms[k]['thermal_energy_MJ'][-1] for k in designs)
    out={**job,'schema':'fusion-pulse/v1','worker':'ubuntu-05','experiment':'reactor','arms':arms,'exhaust':targets,
        'proposal':{**job['proposal'],'pulse_s':parent['proposal']['pulse_s']},'change':dict(parameter='reactor',**designs),
        'solver':{**parent['solver'],'wall_seconds':time.monotonic()-start},'units':parent['units'],'completed_utc':utc(),
        'hypothesis':job['proposal']['hypothesis'],'outcome':dict(metric='thermal_energy_MJ',baseline=b,candidate=c,delta=c-b,at_s=arms['baseline']['t_s'][-1]),
        'limitations':['Prescribed core transport and attached exponential target footprint. One-way core to wall coupling. Fixed split: outer 70%, inner 20%, uniform first wall 10%. Fixed coefficients, no detachment, radiation transport, melting or engineering feasibility prediction.']}
    put(STAGED,out)
    put(JOB,{**job,'status':'awaiting_worker_interpretation','outcome':{k:v['summary'] for k,v in targets.items()},
             'peak_grid_difference_C':{k:v['peak_grid_difference_C'] for k,v in targets.items()}})


def compute(id_):
    cpu_set=sorted(os.sched_getaffinity(0))[:2]
    os.sched_setaffinity(0,cpu_set)
    job=load(JOB)
    if job["pair_id"]!=id_:raise ValueError("Stale job")
    if "burn" in job["proposal"]:
        import burn
        return burn.compute(job,sys.modules[__name__])
    if "reactor" in job["proposal"]:
        compute_reactor(job)
        return
    if "field" in job["proposal"] or "wall" in job["proposal"]:
        compute_field(job)
        return
    import jax
    import torax
    import numpy as np
    job=load(JOB);spec=job["proposal"]
    if job['pair_id']!=id_ or jax.default_backend()!="cpu":raise ValueError("Stale pair or wrong JAX device")
    start=time.monotonic()
    arms={}; refinements={}
    for label in ("baseline","candidate"):
        ensure_active()
        fine=solve_arm(spec,label,.025,32)
        ensure_active()
        coarse=solve_arm(spec,label,.05,24)
        arms[label]=fine
        refinements[label]=dict(coarse_final_MJ=coarse["thermal_energy_MJ"][-1],
                                 fine_final_MJ=fine["thermal_energy_MJ"][-1],
                                 absolute_difference_MJ=abs(fine["thermal_energy_MJ"][-1]-coarse["thermal_energy_MJ"][-1]))
    b,c=arms.values()
    if not (np.allclose(b["t_s"],c["t_s"],atol=1e-7) and np.allclose(b["rho_norm"],c["rho_norm"]) and
            np.allclose(b["heating_MW"],c["heating_MW"],rtol=1e-4,atol=.0001) and
            np.allclose(b["injected_MJ"],c["injected_MJ"],rtol=1e-5,atol=1e-5) and
            np.allclose(b["ti_keV"][0],c["ti_keV"][0],rtol=1e-8) and
            np.allclose(b["te_keV"][0],c["te_keV"][0],rtol=1e-8) and
            np.isclose(b["thermal_energy_MJ"][0],c["thermal_energy_MJ"][0],rtol=1e-8)):
        raise ValueError("Unmatched pulse clock, grid, initial energy or auxiliary heating")
    before,after=b["thermal_energy_MJ"][-1],c["thermal_energy_MJ"][-1]; delta=after-before
    coarse_delta=refinements["candidate"]["coarse_final_MJ"]-refinements["baseline"]["coarse_final_MJ"]
    knob=next(k for k in KNOBS if spec['baseline'][k]!=spec['candidate'][k])
    out={**job,"schema":"fusion-pulse/v1","worker":"ubuntu-05","completed_utc":utc(),
         "solver":{"name":"TORAX","version":torax.__version__,"device":"cpu","wall_seconds":time.monotonic()-start},
         "units":{"t_s":"s","rho_norm":"normalized toroidal flux radius","te_keV":"keV","ti_keV":"keV",
                  "thermal_energy_MJ":"MJ","heating_MW":"MW","injected_MJ":"MJ","sol_power_MW":"MW",
                  "sol_energy_MJ":"MJ","delta_stored_MJ":"MJ","budget_residual_MJ":"MJ"},
         "hypothesis":spec['hypothesis'],"change":{"parameter":knob,"baseline":spec['baseline'][knob],"candidate":spec['candidate'][knob]},
         "arms":arms,"outcome":dict(metric="thermal_energy_MJ",baseline=before,candidate=after,delta=delta,at_s=spec['observe_s']),
         "refinement":dict(arms=refinements,coarse_cells=24,fine_cells=32,coarse_dt_s=.05,fine_dt_s=.025,
                           coarse_delta_MJ=coarse_delta,delta_discrepancy_MJ=abs(delta-coarse_delta),
                           sign_consistent=bool(np.sign(delta)==np.sign(coarse_delta))),
         "limitations":["Circular test geometry; prescribed transport and fixed density/current. Only ion/electron heat equations evolve.",
          "P_SOL_total uses TORAX's smoothed stored-energy derivative. Its time integral is not an independent conservation check.",
          "Thermal energy includes the initial hot plasma. This comparison does not predict fusion power, reactor stability or electrical output."]}
    from bisect import bisect_left
    out['energy_budget']={}
    for label,arm in out['arms'].items():
        pulse=out['proposal']['pulse_s']; times=arm['t_s']; values=arm['thermal_energy_MJ']
        i=min(len(times)-1,max(1,bisect_left(times,pulse)))
        fraction=(pulse-times[i-1])/(times[i]-times[i-1])
        at_off=values[i-1]+fraction*(values[i]-values[i-1])
        out['energy_budget'][label]=dict(input_MJ=arm['injected_MJ'][-1],initial_MJ=values[0],shutoff_MJ=at_off,
                                        final_MJ=values[-1],cooldown_loss_MJ=at_off-values[-1],
                                        mean_cooldown_loss_MW=(at_off-values[-1])/(times[-1]-pulse))
    put(STAGED,out)
    put(JOB,{**job,"status":"awaiting_worker_interpretation","outcome":out["outcome"],"refinement":out["refinement"],"energy_budget":out["energy_budget"]})


def reconcile_empty_completion():
    """Recover only an empty sentinel with no job, while holding the solver lock."""
    if STAGED.exists() and not JOB.exists() and load(STAGED)=={}:
        folder=STATE/'quarantine';folder.mkdir(exist_ok=True)
        STAGED.rename(folder/('empty-completion-'+uuid.uuid4().hex+'.json'))


def summary():
    active=load(JOB) if JOB.exists() else {}
    last=latest()
    if STAGED.exists() and active.get("status")=="running":
        staged=load(STAGED)
        if staged.get("pair_id")==active.get("pair_id"):
            active.update(status="awaiting_worker_interpretation",outcome=staged["outcome"])
            if "refinement" in staged:active["refinement"]=staged["refinement"]
    if active.get("status")=="running" and not STAGED.exists():
        try:
            with lock():
                current=load(JOB)
                if (current.get("status")=="running" and not STAGED.exists()
                    and current.get("pair_id")==active.get("pair_id")):
                    active.update(status="interrupted",error="Solver lock released without a completed pair. Retry the saved proposal. No result is available.")
        except ValueError:
            pass  # live solver owns the lock
    directive=ROOT/"NEXT-DIRECTIVE.txt"
    next_work=directive.read_text()[:2200] if directive.exists() else ""
    if last.get('experiment') == 'burn':
        comparison = {k: {field: last['burn'][k][field] for field in ('net_MWh','peak_C','burn_s','qualifies')}
                      for k in ('baseline','candidate')}
        active = dict(active, previous_operating_points=last['change'], previous_comparison=comparison,
                      file_tool_hint='Write JSON as text or use a terminal heredoc. Read it back before submitting.')
    return {"job":active,"current_operator_commission":next_work,"latest":{k:last.get(k) for k in ('pair_id','parent_pair_id','outcome','orbit_outcome','decision')} if last else None}


def native_submission(run):
    """Identify the assistant tool call whose returned start receipt names this pair."""
    home=Path.home()
    db_path=home/".hermes-vm/state.db" if (home/".hermes-vm/state.db").exists() else home/".hermes/state.db"
    start=datetime.fromisoformat(run["submitted_utc"]).timestamp()
    with sqlite3.connect(db_path.as_uri()+"?mode=ro",uri=True,timeout=3) as db:
        rows=db.execute("SELECT id,session_id,tool_call_id,content FROM messages WHERE role='tool' AND timestamp BETWEEN ? AND ? AND instr(content,?)>0 ORDER BY id LIMIT 30",
                        (start-10,start+3600,run["pair_id"]))
        for result_id,session,call_id,content in rows:
            try:
                output=json.loads(content)["output"]
                if not isinstance(output,str):continue
                receipts=[json.loads(line) for line in output.splitlines() if line.startswith('{"started":')]
                if not any(r.get("started")==run["pair_id"] for r in receipts):continue
            except (ValueError,KeyError,TypeError):
                continue
            request=db.execute("SELECT id,tool_calls FROM messages WHERE role='assistant' AND session_id=? AND id<? AND instr(tool_calls,?)>0 ORDER BY id DESC LIMIT 1",
                               (session,result_id,call_id)).fetchone()
            if request and any(x.get("id")==call_id for x in json.loads(request[1])):
                return dict(session=session,request_message=request[0],result_message=result_id,turn=run["turn"])
        from fusion_receipt import background_receipt
        receipt=background_receipt(db,db_path.parent,run,start)
        if receipt:return receipt
    raise ValueError("Native start receipt is pending; retry publication after the submitting tool call completes")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    subs=parser.add_subparsers(dest="command",required=True)
    r=subs.add_parser("run");r.add_argument("proposal",type=Path)
    f=subs.add_parser("publish");f.add_argument("pair_id");f.add_argument("decision",type=Path)
    subs.add_parser("status")
    c=subs.add_parser("_compute",help=argparse.SUPPRESS);c.add_argument("pair_id");c.add_argument("fd",type=int)
    args=parser.parse_args()
    if args.command=="status":print(json.dumps(summary(),indent=2));return
    if args.command=="_compute":
        try:
            ensure_active()
            compute(args.pair_id)
        except Exception as err:
            put(JOB,{**load(JOB),"status":"failed","error":str(err)[:1000]})
            raise
        finally:os.close(args.fd)
        return
    ensure_active()
    with lock() as handle:
        reconcile_empty_completion()
        if args.command=="run":
            raw=args.proposal.read_bytes()
            if len(raw)>20000:raise ValueError("Proposal exceeds 20 kB")
            if STAGED.exists():raise ValueError("Interpret and publish the completed pair first")
            job=prepare(json.loads(raw))
            job.update(status="running",proposal_sha256=hashlib.sha256(raw).hexdigest())
            if not PYTHON.exists():raise ValueError("TORAX CPU environment is not provisioned")
            put(JOB,job)
            log=STATE/"solver.log"
            env={**os.environ,"JAX_PLATFORMS":"cpu","JAX_ENABLE_X64":"true","OPENBLAS_NUM_THREADS":"1",
                 "JAX_COMPILATION_CACHE_DIR":str(TOOLS/"runtime/jax-cache"),"OMP_NUM_THREADS":"1"}
            with log.open("w") as stream:
                subprocess.Popen([str(PYTHON),str(Path(__file__).resolve()),"_compute",job["pair_id"],str(handle.fileno())],
                                 env=env,start_new_session=True,pass_fds=(handle.fileno(),),
                                 stdout=stream,stderr=subprocess.STDOUT)
            print(json.dumps({"started":job["pair_id"],"next":"Use status; publish your interpretation after both solves."}))
        else:
            if not re.fullmatch(r"[\d-]{10}-[\da-f]{12}",args.pair_id):raise ValueError("Invalid pair ID")
            published=latest()
            if published.get("pair_id")==args.pair_id:
                if STAGED.exists() and load(STAGED).get("pair_id")==args.pair_id:
                    STAGED.unlink()
                if JOB.exists() and load(JOB)["pair_id"]==args.pair_id:
                    put(JOB,{"status":"published","pair_id":args.pair_id})
                print(json.dumps({"published":args.pair_id,"latest":str(LATEST),"outcome":published["outcome"]}))
                return
            run=load(STAGED)
            if args.pair_id!=run["pair_id"] or published.get("pair_id")!=run["parent_pair_id"]:
                raise ValueError("Completed pair or parent does not match")
            run["native_submission"]=native_submission(run)
            run["session"]=run["native_submission"]["session"]
            d=load(args.decision)
            interpretation_limit = 3000 if run.get("experiment") in ("reactor","burn") else 1500
            run["decision"] = {"interpretation": text_field(d, "interpretation", interpretation_limit),
                               "next_question": text_field(d, "next_question")}
            run["published_utc"]=utc();run["status"]="published"
            put(OUT/"pairs"/(args.pair_id+".json"),run);put(LATEST,run)
            for old in sorted((OUT/"pairs").glob("*.json"),key=lambda p:p.stat().st_mtime,reverse=True)[4:]:old.unlink()
            STAGED.unlink();put(JOB,{"status":"published","pair_id":args.pair_id})
            print(json.dumps({"published":args.pair_id,"latest":str(LATEST),"outcome":run["outcome"]}))


if __name__=="__main__":
    try:main()
    except (ValueError,KeyError,OSError) as err:raise SystemExit(str(err))
