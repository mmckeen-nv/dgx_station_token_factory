"""Operator CPU coupling validation. Does not publish or author worker designs.
Waveform fixed-point iteration: every transport sweep starts from the SAME
initial state and takes a time-dependent solved geometry, not reset temperatures.
"""
import os,sys,json,time,subprocess,copy,argparse,hashlib
from pathlib import Path
os.environ.setdefault('JAX_PLATFORMS','cpu');os.environ.setdefault('OPENBLAS_NUM_THREADS','1');os.environ.setdefault('OMP_NUM_THREADS','1')
if hasattr(os,'sched_getaffinity'):os.sched_setaffinity(0,set(sorted(os.sched_getaffinity(0))[:2]))
import numpy as np
from bisect import bisect_right
import torax
from torax._src.geometry.eqdsk import EQDSKConfig
ROOT=Path(__file__).resolve().parents[1]

def build(x,path):
    path.mkdir(parents=True,exist_ok=True);inp=path/'input.json'
    code_hash=hashlib.sha256(b''.join((ROOT/'coupling'/n).read_bytes() for n in ('equilibrium.py','pressure_profile.py'))).hexdigest()
    stamp=path/'solver-source.sha256'
    cached=stamp.exists() and stamp.read_text()==code_hash and inp.exists() and json.loads(inp.read_text())==x and (path/'equilibrium.json').exists() and (path/'equilibrium.geqdsk').exists()
    inp.write_text(json.dumps(x))
    if not cached:
      with (path/'solver.log').open('w') as log:
        subprocess.run([str(ROOT/'runtime/equilibrium-env/bin/python'),str(ROOT/'coupling/equilibrium.py'),str(inp),str(path)],stdout=log,stderr=log,timeout=180,check=True)
    eq=json.loads((path/'equilibrium.json').read_text())
    if hashlib.sha256((path/'equilibrium.geqdsk').read_bytes()).hexdigest()!=eq['geqdsk_sha256']:
        raise ValueError('Equilibrium export hash mismatch')
    stamp.write_text(code_hash)
    cfg=EQDSKConfig.model_validate(dict(model_name='eqdsk',geometry_file=str(path/'equilibrium.geqdsk'),cocos=7,n_rho=32,last_surface_factor=.95,n_surfaces=100,target_psi_grid_resolution=256))
    return eq,json.loads(cfg.model_dump_json())

def transport(cfg):
    import jax
    if jax.default_backend()!='cpu':raise ValueError('CPU required')
    m=torax.ToraxConfig.from_dict(cfg);h=torax.run_simulation(m,progress_bar=False)
    if h.sim_error!=torax.SimError.NO_ERROR:raise ValueError(h.sim_error.name)
    ds=h.simulation_output_to_xr()
    result={k:np.asarray(ds[path].values,dtype=float) for k,path in dict(t='time',rho='rho_norm',pressure='profiles/pressure_total',psi='profiles/psi_norm',energy='scalars/W_thermal_total',volume='profiles/volume',heating='scalars/P_generic_heat_total',alpha='scalars/P_alpha_total',fusion='scalars/P_fusion',sol='scalars/P_SOL_total',ti='profiles/T_i',te='profiles/T_e').items()}
    result['psi_rho']=np.asarray(ds[ds['profiles/psi_norm'].dims[-1]].values,dtype=float)
    if any(not np.isfinite(v).all() for v in result.values()):raise ValueError('Nonfinite transport data')
    return result

def row_at(d,key,t):return np.array([np.interp(t,d['t'],v) for v in d[key].T])

def pressure_input(d,t,eq):
    # TORAX psi_norm terminates at the modeled 0.95 full-domain flux surface.
    u=np.interp(d['rho'],d['psi_rho'],row_at(d,'psi',t))*.95;p=row_at(d,'pressure',t)
    if abs(u[0])>1e-5 or abs(u[-1]-.95)>1e-5 or not np.all(np.diff(u)>0):raise ValueError('Unexpected flux coordinates')
    u[0]=0;u[-1]=.95
    return dict(psi_norm=[*u,1.],pressure_Pa=[*p,eq['pedestal_pressure_Pa']])

def residual(d,t,eq):
    # Compare pressure at the SAME poloidal flux, not two different rho grids.
    u=np.interp(d['rho'],d['psi_rho'],row_at(d,'psi',t))*.95;p=row_at(d,'pressure',t)
    target=np.interp(u,np.linspace(0,1,len(eq['pressure_Pa'])),eq['pressure_Pa'])
    return float(np.linalg.norm(p-target)/max(np.linalg.norm(p),1.))

def temporal_errors(d,knots,eqs):
    errors={}
    for i,t in enumerate(d['t']):
        j=max(0,min(len(knots)-2,bisect_right(knots,float(t))-1))
        left,right=knots[j:j+2];f=(t-left)/(right-left)
        u=np.interp(d['rho'],d['psi_rho'],d['psi'][i])*.95
        target=sum(w*np.interp(u,np.linspace(0,1,len(eq['pressure_Pa'])),eq['pressure_Pa']) for w,eq in ((1-f,eqs[left]),(f,eqs[right])))
        p=d['pressure'][i];errors[float(t)]=float(np.linalg.norm(p-target)/max(np.linalg.norm(p),1.))
    return errors

def main(a, checkpoint=lambda: None):
    ref=json.loads(Path(a.reference).read_text());cfg=copy.deepcopy(ref['config']);eq0=ref['equilibrium']
    cfg['time_step_calculator'].update(t_final=a.end,dt=a.dt)
    cfg['geometry']['calc_Phi_b_dot']=True
    root=Path(a.out);root.mkdir(parents=True,exist_ok=True)
    if (root/'accepted.json').exists():raise ValueError('Use a new output directory; preserve accepted evidence')
    (root/'run-manifest.json').write_text(json.dumps(dict(arguments=vars(a),source_sha256={n:hashlib.sha256((ROOT/'coupling'/n).read_bytes()).hexdigest() for n in ('benchmark_coupling.py','equilibrium.py','pressure_profile.py')},reference_sha256=hashlib.sha256(Path(a.reference).read_bytes()).hexdigest()),indent=2))
    knots=np.arange(0,a.end+a.interval*.5,a.interval).tolist()
    if abs(knots[-1]-a.end)>1e-8:raise ValueError('End must be multiple of coupling interval')
    eqs={t:eq0 for t in knots};configs={t:copy.deepcopy(cfg['geometry']) for t in knots}
    if a.seed:
        seed=Path(a.seed);last=json.loads((seed/'checks.json').read_text())[-1]
        if (seed/'config.json').exists() and (seed/'pressure-frames.json').exists():
            saved=json.loads((seed/'config.json').read_text())['geometry']
            frames=json.loads((seed/'pressure-frames.json').read_text())
            for text_t,frame in frames.items():
                t=float(text_t)
                if not 0<t<=a.end:continue
                eqs[t]=frame
                configs[t]=copy.deepcopy(saved)
                configs[t]['eqdsk_data']=saved['eqdsk_data'][text_t]
        else:
            for t in last['knots']:
                if not 0<t<=a.end:continue
                matches=list(seed.glob(f'sweep-*/t-{t:g}/equilibrium.json'))
                if not matches:raise ValueError(f'Missing seed equilibrium at {t}')
                path=max(matches,key=lambda p:int(p.parent.parent.name.split('-')[-1]))
                eqs[t]=json.loads(path.read_text())
                g=EQDSKConfig.model_validate(dict(model_name='eqdsk',geometry_file=str(path.with_name('equilibrium.geqdsk')),cocos=7,n_rho=32,last_surface_factor=.95,n_surfaces=100,target_psi_grid_resolution=256))
                configs[t]=json.loads(g.model_dump_json())
        knots=sorted(eqs)
    checks=[];prev=None;start=time.monotonic()
    for sweep in range(a.sweeps):
        checkpoint()
        cfg['geometry']=copy.deepcopy(configs[0]);cfg['geometry']['eqdsk_data']={t:configs[t]['eqdsk_data'] for t in knots};cfg['geometry']['calc_Phi_b_dot']=True
        (root/'config.json').write_text(json.dumps(cfg))
        (root/'pressure-frames.json').write_text(json.dumps({t:{k:e[k] for k in ('pressure_Pa','geqdsk_sha256','pedestal_pressure_Pa')} for t,e in eqs.items()}))
        d=transport(cfg);np.savez_compressed(root/f'transport-{sweep}.npz',**d)
        errors=temporal_errors(d,knots,eqs)
        # Full-profile initial pressure mismatch must not be masked by endpoint convergence.
        score=dict(sweep=sweep,max_pressure_mismatch=max(errors.values()),knots=knots,pressure_errors=errors,
            initial_energy_J=float(d['energy'][0]),final_energy_J=float(d['energy'][-1]),wall_s=time.monotonic()-start)
        checks.append(score);print(json.dumps({k:v for k,v in score.items() if k!='pressure_errors'}),flush=True)
        (root/'checks.json').write_text(json.dumps(checks,indent=2))
        if max(errors.values())<a.tolerance:
            (root/'accepted.json').write_text(json.dumps(dict(status='pilot_converged',checks=checks,interval_s=a.interval,limits='Quasi-static fixed Ip/current-shape closure; not dynamic MHD or plant validation')));return dict(transport=d,config=cfg,equilibria=eqs,checks=checks)
        if sweep+1==a.sweeps:break
        # Resolve rapid transients instead of reporting only convenient endpoints.
        # Resolve different intervals, not two adjacent samples of the same peak.
        schedule=cfg['sources']['generic_heat']['P_total']
        insert=[float(t) for t in schedule if 0<float(t)<a.end and float(t) not in knots]
        used=set()
        for t,e in sorted(errors.items(),key=lambda kv:kv[1],reverse=True):
            segment=max(0,min(len(knots)-2,bisect_right(knots,t)-1))
            if t in knots or t in insert or e<=a.tolerance or segment in used:continue
            insert.append(t);used.add(segment)
            if len(used)>=4:break
        for t in insert:
            j=max(0,min(len(knots)-2,bisect_right(knots,t)-1));left,right=knots[j:j+2];f=(t-left)/(right-left)
            eqs[t]=copy.deepcopy(eqs[left]);eqs[t]['pressure_Pa']=((1-f)*np.array(eqs[left]['pressure_Pa'])+f*np.array(eqs[right]['pressure_Pa'])).tolist()
        knots=sorted(knots+insert)
        for t in knots[1:]:
            checkpoint()
            if t not in insert and errors[t]<a.tolerance*.5:
                continue
            x=copy.deepcopy(eq0['controls']);p=pressure_input(d,t,eq0)
            # Under-relax pressure inputs; do not modify evolved temperatures.
            old=np.interp(p['psi_norm'],np.linspace(0,1,len(eqs[t]['pressure_Pa'])),eqs[t]['pressure_Pa'])
            p['pressure_Pa']=(a.relax*np.array(p['pressure_Pa'])+(1-a.relax)*old).tolist()
            x['transport_pressure']=p
            eqs[t],configs[t]=build(x,root/f'sweep-{sweep+1}'/f't-{t:g}')
        prev=d
    raise SystemExit('Coupling did not converge; leave live solver unchanged')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--dt',type=float,default=.0625);p.add_argument('--seed');p.add_argument('--reference',default='/tmp/equilibrium-transport-reference.json');p.add_argument('--out',required=True);p.add_argument('--end',type=float,default=2.);p.add_argument('--interval',type=float,default=1.);p.add_argument('--sweeps',type=int,default=6);p.add_argument('--relax',type=float,default=1.);p.add_argument('--tolerance',type=float,default=.02);main(p.parse_args())
