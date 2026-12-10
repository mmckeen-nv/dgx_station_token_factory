"""Staged worker adapter. Not installed in the live worker until validation passes.

Receives the worker's configuration without choosing any design parameters.
A failed coupling/refinement cannot be returned as an accepted experiment.
"""
import base64
import gzip
from copy import deepcopy
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import numpy as np
from benchmark_coupling import main
from refine_run import refine


def solve(config, equilibrium, directory, checkpoint):
    root=Path(directory);root.mkdir(parents=True,exist_ok=True)
    reference=root/'reference.json'
    reference.write_text(json.dumps(dict(config=config,equilibrium=equilibrium)))
    end=float(config['time_step_calculator']['t_final'])
    args=SimpleNamespace(reference=str(reference),out=str(root/'coupled'),end=end,
                         interval=10.,sweeps=16,relax=1.,tolerance=.0125,dt=.03125,seed=None)
    result=main(args,checkpoint=checkpoint)
    checkpoint()
    refinement=refine(root/'coupled')
    checkpoint()
    return arm_from_result(result,refinement,args.dt),result['equilibria']


def arm_from_result(result, refinement, dt):
    if not refinement.get('passed'):raise ValueError('Refinement required')
    d=result['transport'];t=d['t'];cfg=result['config']
    integral=lambda v:np.r_[0.,np.cumsum(np.diff(t)*.5*(v[:-1]+v[1:]))]
    W=d['energy']/1e6;P=d['heating']/1e6;sol=d['sol']/1e6;alpha=d['alpha']/1e6
    heating=integral(P);loss=integral(sol);stored=W-W[0]
    checks=result['checks'][-1]
    errors=checks['pressure_errors']
    # Thermal pressure change is physical; distinguish it from force-balance mismatch.
    initial=d['pressure'][0]
    change=np.linalg.norm(d['pressure']-initial,axis=1)/np.linalg.norm(initial)
    full_config=json.dumps(cfg,sort_keys=True).encode()
    display_config=deepcopy(cfg);display_config['geometry'].pop('eqdsk_data',None)
    arm=dict(t_s=t.tolist(),rho_norm=d['rho'].tolist(),te_keV=d['te'].tolist(),ti_keV=d['ti'].tolist(),
             thermal_energy_MJ=W.tolist(),heating_MW=P.tolist(),injected_MJ=heating.tolist(),
             fusion_MW=(d['fusion']/1e6).tolist(),alpha_MW=alpha.tolist(),
             sol_power_MW=sol.tolist(),sol_energy_MJ=loss.tolist(),delta_stored_MJ=stored.tolist(),
             budget_residual_MJ=(heating-stored-loss).tolist(),
             heating_alpha_minus_storage_and_sol_MJ=(heating+integral(alpha)-stored-loss).tolist(),
             config=display_config,config_sha256=hashlib.sha256(full_config).hexdigest(),
             config_encoding='gzip+base64',config_gzip_base64=base64.b64encode(gzip.compress(full_config,mtime=0)).decode(),
             config_representation='Display subset; lossless complete solver configuration in config_gzip_base64',
             equilibrium=result['equilibria'][0.],pressure_profile_relative_drift=change.tolist(),
             equilibrium_pressure_relative_mismatch=[errors[float(v)] for v in t],
             coupling=dict(model='freegs-pressure-waveform-v1',transport_dt_s=dt,
                           equilibrium_times_s=sorted(result['equilibria']),max_pressure_mismatch=checks['max_pressure_mismatch'],
                           refinement=refinement,sweeps=len(result['checks']),
                           closure='Fixed total Ip and analytic current closure; fixed density; quasi-static, not MHD'))
    return arm
