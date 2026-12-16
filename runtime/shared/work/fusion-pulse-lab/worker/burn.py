"""Matched D-T cycle on two CPU cores. Plant constants are scenario assumptions."""
from copy import deepcopy
import time

REFERENCE = dict(flat_MW=45., location=.15, expansion=3.)
BOUNDS = dict(flat_MW=(5,100), location=(0,.7), expansion=(1,6))
PLANT = dict(start_s=10., pulse_s=60., dwell_s=20., blanket_capture=.9,
             conversion=.36, heater_efficiency=.5, services_MW=30.,
             fusion_threshold_MW=50., minimum_duration_s=10., surface_limit_C=1200.)

GEOMETRY = dict(major_m=(3.,8.),minor_m=(.8,2.5),elongation=(1.,2.1),field_T=(2.,8.),current_MA=(2.,18.),gap_m=(.02,.25),triangularity=(-.3,.6),pressure_kPa=(50.,2000.))
CLASSIC_CHAMBER = dict(major_m=6.2,minor_m=2.,elongation=1.72,field_T=5.3,current_MA=15.,gap_m=.08,triangularity=.3,pressure_kPa=150.)

def validate(x):
    if not isinstance(x,dict) or set(x)!=set(BOUNDS)|set(GEOMETRY):raise ValueError('Expected '+str(BOUNDS|GEOMETRY))
    for key,(lo,hi) in (BOUNDS|GEOMETRY).items():
        if type(x[key]) not in (float,int) or not lo<=x[key]<=hi:raise ValueError(f'{key} outside [{lo},{hi}]')

    if x["major_m"]/x["minor_m"]<2.4:raise ValueError("Aspect ratio below modeled range")


def evaluate(arm, settings, *, bins=96, depth=32):
    import numpy as np
    from exhaust import CLASSIC, solve
    t=np.asarray(arm['t_s']); aux=np.asarray(arm['heating_MW'])
    fusion=np.asarray(arm['fusion_MW']); alpha=np.asarray(arm['alpha_MW'])
    def accumulated(power):
        return np.r_[0.,np.cumsum(np.diff(t)*(power[1:]+power[:-1])*.5)]
    # All deposited plasma heating (including alpha slowing down) drives the wall balance.
    wall_arm=dict(arm,injected_MJ=(np.asarray(arm['injected_MJ'])+accumulated(alpha)).tolist())
    chamber=CLASSIC_CHAMBER|settings
    design=dict(CLASSIC, major_m=chamber['major_m'], minor_m=chamber['minor_m'], flux_expansion=settings['expansion'],
                elongation=chamber['elongation'],gap_m=chamber['gap_m'])
    wall=solve(wall_arm,design,bins=bins,depth=depth)
    peak=np.array([max(frame['surface_C']) for frame in wall['frames']])
    # Blanket neutron heat only. No credit for wall heat, plasma inventory or decay during dwell.
    gross=(fusion-alpha)*PLANT['blanket_capture']*PLANT['conversion']
    net=gross-aux/PLANT['heater_efficiency']-PLANT['services_MW']
    start_MJ=arm['thermal_energy_MJ'][0]/PLANT['heater_efficiency']+PLANT['start_s']*PLANT['services_MW']
    dwell_MJ=PLANT['dwell_s']*PLANT['services_MW']
    total=(-start_MJ+accumulated(net)[-1]-dwell_MJ)/3600
    # Count complete consecutive sampling intervals meeting both thresholds after the ramp.
    good=(t>=10-1e-8)&(fusion>=PLANT['fusion_threshold_MW'])&(alpha>=aux)
    longest=span=0.
    for i,dt in enumerate(np.diff(t)):
        span=span+dt if good[i] and good[i+1] else 0.
        longest=max(longest,span)
    return dict(net_MWh=float(total),burn_s=float(longest),peak_C=float(max(peak)),
                qualifies=bool(longest>=PLANT['minimum_duration_s']-1e-8 and max(peak)<=PLANT['surface_limit_C']),
                gross_MWh=float(accumulated(gross)[-1]/3600),aux_electric_MWh=float(accumulated(aux)[-1]/3600/PLANT['heater_efficiency']),
                startup_MWh=start_MJ/3600,dwell_MWh=dwell_MJ/3600,
                plateau_sustained=bool(np.all(good[(t>=10-1e-8)&(t<=t[-1]-2+1e-8)])),
                net_MW=net.tolist(),surface_C=peak.tolist(),burn_samples=good.tolist(),
                target_C=[[max(f['surface_C'][i:i+bins//24]) for i in range(0,2*bins,bins//24)] for f in wall['frames']])


def confirmation_due(parent, winner):
    if parent.get('phase')=='confirmation':
        return False
    score=parent['burn'][winner]
    return score['qualifies'] and score['net_MWh']>0 and score.get('refined_pass',False)

def plan(parent,candidate):
    proof=False
    base=REFERENCE
    if parent.get('experiment')=='burn' and parent.get('equilibrium_model')=='freegs-pressure-waveform-v1':
        prev=parent['burn']; change=parent['change']
        # Select a feasible incumbent by whole-cycle energy; during search prefer longer safe burns.
        def rank(k):
            v=prev[k]
            if v.get('refined_pass') and v['net_MWh']>0:
                return (3, v['net_MWh'])
            if v['qualifies']:
                return (2, v['net_MWh'])
            if v['peak_C'] <= PLANT['surface_limit_C']:
                return (1, v['burn_s'], v['net_MWh'])
            return (0, -v['peak_C'], v['burn_s'], v['net_MWh'])
        winner=max(('baseline','candidate'),key=rank)
        base=change[winner]
        proof=confirmation_due(parent,winner)
    base=CLASSIC_CHAMBER|base
    end=600. if proof else 60.
    settings=dict(baseline=base,candidate=candidate)
    if proof:
        if settings['candidate']!=base:raise ValueError('Confirmation requires exact published winning settings: '+str(base))
        settings['baseline']=CLASSIC_CHAMBER|REFERENCE
    elif not parent.get('chamber_design') and all(settings['candidate'][k]==base[k] for k in ('major_m','minor_m','elongation','gap_m','triangularity')):
        raise ValueError('Change chamber geometry versus incumbent '+str(base))
    if not proof and settings['candidate']==base:raise ValueError('Choose a new experimental setting')
    return settings, end, proof

def compute(job,api):
    import torax,jax
    from torax.examples.basic_config import CONFIG
    if jax.default_backend()!='cpu':raise ValueError('Expected CPU backend')
    start=time.monotonic(); parent=api.latest()
    if parent['pair_id']!=job['parent_pair_id']:raise ValueError('Parent changed')
    settings,end,proof=plan(parent,job['proposal']['burn'])
    arms={};scores={};equilibria={};evolving_equilibria={}
    from equilibrium_bridge import build,initialize_pressure
    from pathlib import Path
    for name,x in settings.items():
        api.ensure_active();cfg=deepcopy(CONFIG)
        equilibria[name],cfg['geometry']=build(x,api.TOOLS/'runtime/equilibria'/job['pair_id']/name)
        cfg['profile_conditions'].pop('I_p',None)
        cfg['profile_conditions'].update(I_p_source='geometry',psi_source='geometry')
        cfg['plasma_composition']['main_ion']={'D':.5,'T':.5}
        initialize_pressure(cfg,equilibria[name])
        cfg['numerics'].update(evolve_current=False,evolve_density=False,evolve_ion_heat=True,evolve_electron_heat=True)
        cfg['time_step_calculator']=dict(calculator_type='fixed',dt=.25,t_final=end)
        cfg['sources']=dict(ei_exchange={},fusion={},generic_heat=dict(gaussian_location=x['location'],gaussian_width=.25,
            P_total={0.:60e6,8.:60e6,10.:x['flat_MW']*1e6,end-2:x['flat_MW']*1e6,end:0.}))
        import sys
        sys.path.insert(0,str(api.TOOLS/'coupling'))
        from staged_bridge import solve as solve_coupled
        arm,evolving_equilibria[name]=solve_coupled(cfg,equilibria[name],api.TOOLS/'runtime/equilibria'/job['pair_id']/name/'pressure-coupling',api.ensure_active)
        import numpy as np
        scores[name]=evaluate(arm,x)
        # Quasi-static coupling is checked, but does not alone validate a reactor power proof.
        scores[name]['pressure_equilibrium_consistent']=True
        scores[name]['equilibrium_validated_for_burn']=False
        score=scores[name]
        if score['qualifies'] and score['net_MWh']>0 and score['equilibrium_validated_for_burn']:
            api.ensure_active()
            fine=deepcopy(cfg)
            fine['geometry']['n_rho']=48
            fine['time_step_calculator']['dt']=.125
            checked=evaluate(api.solve_config(fine,end),x,bins=192,depth=48)
            score['refinement']={k:checked[k] for k in ('peak_C','burn_s','net_MWh','qualifies')}
            required=end-12 if proof else PLANT['minimum_duration_s']
            score['refined_pass']=checked['qualifies'] and checked['net_MWh']>0 and checked['burn_s']>=required-1e-6 and (not proof or checked['plateau_sustained'])
        # Retain all solver samples and scalar precision. Bound portable profile payload.
        for field in ('ti_keV','te_keV'):
            arm[field]=[[round(v,5) for v in row] for row in arm[field]]
        arms[name]=arm
    obj={n:s['net_MWh'] for n,s in scores.items()}
    out=dict(job,schema='fusion-pulse/v1',worker='ubuntu-05',experiment='burn',chamber_design=True,equilibrium_model='freegs-pressure-waveform-v1',arms=arms,burn=scores,plant=dict(PLANT,pulse_s=end),phase='confirmation' if proof else 'screening',
             change=dict(parameter='burn',**settings),solver=dict(name='TORAX',version=torax.__version__,device='cpu',wall_seconds=time.monotonic()-start),
             hypothesis=job['proposal']['hypothesis'],completed_utc=api.utc(),outcome=dict(metric='net_MWh',at_s=end,delta=obj['candidate']-obj['baseline'],**obj))
    out['units']=dict(t_s='s',rho_norm='normalized toroidal flux radius',te_keV='keV',ti_keV='keV',
                      thermal_energy_MJ='MJ',heating_MW='MW',injected_MJ='MJ',fusion_MW='MW',alpha_MW='MW',
                      sol_power_MW='MW',sol_energy_MJ='MJ',delta_stored_MJ='MJ',budget_residual_MJ='MJ',
                      heating_alpha_minus_storage_and_sol_MJ='MJ',burn_s='s',net_MWh='MWh',peak_C='degC')
    out['confirmation_passed']=bool(proof and scores['candidate']['qualifies'] and scores['candidate']['net_MWh']>0
                                    and scores['candidate'].get('refined_pass',False) and scores['candidate']['plateau_sustained'] and scores['candidate']['burn_s']>=end-12-1e-6)
    import sys
    sys.path.insert(0,str(api.TOOLS/'presentation'))
    # Import the staged time-matched renderer, while retaining shared Boris integrator.
    import importlib.util
    spec=importlib.util.spec_from_file_location('coupled_equilibrium_orbits',api.TOOLS/'coupling/presentation/equilibrium_orbits.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    out['orbits']=module.simulate_evolving(out,evolving_equilibria)
    out['limitations']=['Pressure and geometry are iterated to quasi-static consistency with fixed total current/current-shape closure and fixed density. This is not evolving-current MHD.', 'No MHD stability, turbulence prediction, engineering-qualified coils, neutral/SOL or tritium cycle. Net electricity is a scenario estimate, not reactor validation.', 'Coupled pressure and temporal refinement checks are required for publication. This alone does not establish a validated net-electricity reactor; the 600 s success gate remains off.']
    api.put(api.STAGED,out)
    api.put(api.JOB,dict(job,status='awaiting_worker_interpretation',settings=settings,
        outcome={n:{k:v for k,v in s.items() if not isinstance(v,list)} for n,s in scores.items()}))
