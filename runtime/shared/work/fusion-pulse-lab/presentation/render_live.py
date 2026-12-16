"""Render an accepted Ubuntu-05 TORAX pair to a portable, offline HTML artifact."""
import argparse
import base64
import bisect
import json
import math
import os
from pathlib import Path
import tempfile

ASSETS=Path(__file__).resolve().parent


def finite(value):
    return type(value) in (int,float) and math.isfinite(value)


def sequence(values,name,*,length=None,minimum=1,increasing=False):
    if not isinstance(values,list) or len(values)<minimum or (length is not None and len(values)!=length):
        raise ValueError(f"Invalid {name} shape")
    if not all(finite(v) for v in values):
        raise ValueError(f"Non-finite {name}")
    if increasing and any(a>=b for a,b in zip(values,values[1:])):
        raise ValueError(f"Nonmonotonic {name}")


def validate(pair):
    if not isinstance(pair,dict) or pair.get("schema")!="fusion-pulse/v1" or pair.get("worker")!="ubuntu-05":
        raise ValueError("Expected Ubuntu-05 fusion-pulse/v1")
    solver=pair["solver"]
    if str(solver.get("name","")).upper()!="TORAX" or not solver.get("version") or str(solver.get("device","")).lower()!="cpu":
        raise ValueError("Expected a versioned TORAX CPU publication")
    for name in ("pair_id","published_utc","hypothesis"):
        if not isinstance(pair.get(name),str) or not pair[name].strip():
            raise ValueError(f"Missing {name}")
    for key in ("interpretation","next_question"):
        if not isinstance(pair["decision"].get(key),str) or not pair["decision"][key].strip():
            raise ValueError(f"Missing worker decision {key}")
    for key in ("baseline","candidate","parameter"):
        if key not in pair["change"]:raise ValueError("Missing changed parameter")
    if pair.get('equilibrium_model'):
        import hashlib
        for name in ('baseline','candidate'):
            arm=pair['arms'][name];eq=arm['equilibrium']
            if arm['config']['geometry']['model_name']!='eqdsk' or eq['device']!='cpu':raise ValueError('Equilibrium geometry bypassed')
            if hashlib.sha256(eq['geqdsk'].encode()).hexdigest()!=eq['geqdsk_sha256']:raise ValueError('Equilibrium evidence hash mismatch')
            check=eq['mesh_checks'][-1]
            if check['relative_flux_change']>1e-6 or check['gs_relative_residual']>.03 or eq['flux_mesh_change']>.05:raise ValueError('Equilibrium acceptance failed')
            if pair['orbits']['arms'][name].get('model')!='FreeGS static equilibrium':raise ValueError('Missing solved-field animation')
            if pair['equilibrium_model']=='freegs-pressure-waveform-v1':
                import zlib
                if arm.get('config_encoding')!='gzip+base64':raise ValueError('Missing complete solver configuration')
                decoder=zlib.decompressobj(16+zlib.MAX_WBITS)
                full=decoder.decompress(base64.b64decode(arm['config_gzip_base64'],validate=True),32*1024**2+1)
                if not decoder.eof or decoder.unused_data or len(full)>32*1024**2 or hashlib.sha256(full).hexdigest()!=arm['config_sha256']:
                    raise ValueError('Invalid complete solver configuration')
                full_config=json.loads(full)
                if not full_config['geometry'].get('calc_Phi_b_dot') or not isinstance(full_config['geometry'].get('eqdsk_data'),dict):
                    raise ValueError('Missing time-dependent geometry')
                coupling=arm['coupling'];fine=coupling['refinement']
                if coupling['max_pressure_mismatch']>=.02 or not fine['passed'] or fine['max_pressure_mismatch']>=.02:
                    raise ValueError('Pressure-equilibrium coupling not validated')
                sequence(arm['equilibrium_pressure_relative_mismatch'],'coupling residual',length=len(arm['t_s']))
                if max(arm['equilibrium_pressure_relative_mismatch'])>=.02:raise ValueError('Coupling trace exceeds acceptance')
                frames=pair['orbits']['arms'][name]['frames']
                sequence([frame['time_s'] for frame in frames],'solved field times',minimum=2,increasing=True)
                for frame in frames:
                    if frame['snapshot']['launch_s']!=frame['time_s'] or not frame['snapshot'].get('equilibrium_surfaces'):
                        raise ValueError('Missing time-matched solved-field visual')
            sequence(eq['R_m'],'equilibrium R',minimum=3,increasing=True)
            sequence(eq['Z_m'],'equilibrium Z',minimum=3,increasing=True)
            for field in ('Br_T','Bz_T','Bphi_T','psi_norm'):
                if len(eq[field])!=len(eq['R_m']):raise ValueError('Invalid equilibrium grid')
                for row in eq[field]:sequence(row,field,length=len(eq['Z_m']))
    ranges=[]
    for name in ("baseline","candidate"):
        arm=pair["arms"][name]
        times,rho=arm["t_s"],arm["rho_norm"]
        sequence(times,name+" time",minimum=2,increasing=True)
        sequence(rho,name+" normalized radius",minimum=2,increasing=True)
        if rho[0]<0 or rho[-1]>1.000001:raise ValueError("Invalid normalized radius")
        for col in ("te_keV","ti_keV"):
            if len(arm[col])!=len(times):raise ValueError(f"Missing {col} frames")
            for row in arm[col]:
                sequence(row,col,length=len(rho))
                if min(row)<0:raise ValueError("Negative temperature")
        for col in ("thermal_energy_MJ","heating_MW","injected_MJ"):
            sequence(arm[col],col,length=len(times))
            if min(arm[col]) < -1e-8:raise ValueError(f"Negative {col}")
        if any(b<a-1e-7 for a,b in zip(arm["injected_MJ"],arm["injected_MJ"][1:])):
            raise ValueError("Cumulative external heating decreased")
        ranges.append((times[0],times[-1]))
    start=max(r[0] for r in ranges)
    end=min(r[1] for r in ranges)
    outcome=pair["outcome"]
    burn=pair.get('experiment')=='burn'
    metric='net_MWh' if burn else 'thermal_energy_MJ'
    if end<=start or outcome.get("metric")!=metric or not finite(outcome.get("at_s")) or not start-1e-10<=outcome["at_s"]<=end+1e-10:
        raise ValueError("Invalid common comparison interval or metric")
    if not all(finite(outcome.get(k)) for k in ("baseline","candidate","delta")):
        raise ValueError("Incomplete thermal energy comparison")
    for name in ("baseline","candidate"):
        arm=pair["arms"][name]
        times=arm["t_s"]
        if burn:
            score=pair['burn'][name]
            for key in ('net_MW','surface_C'):
                sequence(score[key],key,length=len(times))
            for key in ('fusion_MW','alpha_MW'):sequence(arm[key],key,length=len(times))
            plant=pair['plant']
            cycle=sum((a+b)*.5*(y-x) for a,b,x,y in zip(score['net_MW'],score['net_MW'][1:],times,times[1:]))/3600-score['startup_MWh']-score['dwell_MWh']
            span=duration=0.
            for i in range(1,len(times)):
                meets=lambda j: times[j]>=10-1e-8 and arm['fusion_MW'][j]>=plant['fusion_threshold_MW'] and arm['alpha_MW'][j]>=arm['heating_MW'][j]
                span=span+times[i]-times[i-1] if meets(i-1) and meets(i) else 0.
                duration=max(duration,span)
            if not math.isclose(duration,score['burn_s'],abs_tol=1e-6) or not math.isclose(cycle,outcome[name],abs_tol=1e-8):
                raise ValueError('Cycle integral or sustained-burn duration disagrees with trace')
            continue
        values=arm["thermal_energy_MJ"]
        t=min(times[-1],max(times[0],outcome["at_s"]))
        pos=bisect.bisect_left(times,t)
        if times[pos] == t:
            observed=values[pos]
        else:
            f=(t-times[pos-1])/(times[pos]-times[pos-1])
            observed=values[pos-1]+f*(values[pos]-values[pos-1])
        if not math.isclose(observed,outcome[name],rel_tol=1e-5,abs_tol=2e-4):
            raise ValueError(f"Outcome disagrees with {name} thermal energy at evaluation time")
    if not math.isclose(outcome["candidate"]-outcome["baseline"],outcome["delta"],rel_tol=1e-5,abs_tol=2e-4):
        raise ValueError("Inconsistent thermal energy delta")


def publish(manifest, output):
    source=Path(manifest)
    with source.open('rb') as f:
        raw=f.read(32*1024*1024+1)
    if len(raw)>32*1024*1024:raise ValueError("Pair exceeds renderer input limit")
    pair=json.loads(raw)
    validate(pair)
    data=json.dumps(pair,ensure_ascii=True,allow_nan=False,separators=(',',':')).replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')
    from orbits import simulate
    trajectories=json.dumps(None if 'orbits' in pair else simulate(pair),separators=(',',':'),allow_nan=False)
    vessel=base64.b64encode((ASSETS/'vessel.webp').read_bytes()).decode('ascii')
    template='burn.html' if pair.get('experiment')=='burn' else 'comparison.html'
    html=(ASSETS/template).read_text(encoding='utf-8').replace('__CUTAWAY_JS__',(ASSETS/'cutaway.js').read_text()).replace('__VESSEL_WEBP__',vessel).replace('__ORBITS_JSON__',trajectories).replace('__PAIR_JSON__',data)
    output=Path(output)
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=output.parent,delete=False) as f:
        tmp=Path(f.name)
        try:
            f.write(html.encode('utf-8')); f.flush()
            os.fchmod(f.fileno(),0o644)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
    try:os.replace(tmp,output)
    finally:tmp.unlink(missing_ok=True)
    return output


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('manifest',type=Path)
    cli.add_argument('--out',required=True,type=Path)
    args=cli.parse_args()
    try:print(publish(args.manifest,args.out))
    except (ValueError,OSError,KeyError,TypeError) as error:cli.exit(1,f"Publication rejected: {error}\n")
