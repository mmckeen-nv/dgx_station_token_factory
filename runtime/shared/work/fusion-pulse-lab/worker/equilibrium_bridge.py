"""Validated CPU solver boundary and portable TORAX geometry adapter."""
import json, os, subprocess, hashlib
from pathlib import Path

def build(settings, directory):
    import torax
    root=Path(__file__).resolve().parents[1]
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    # Keep six job directories; each job owns only its own output.
    if directory.parent.parent.name=='equilibria':
        import shutil
        jobs=sorted((p for p in directory.parent.parent.iterdir() if p.is_dir()),key=lambda p:p.stat().st_mtime,reverse=True)
        for old in jobs[6:]:
            if old!=directory.parent:shutil.rmtree(old)
    inp=directory/'controls.json';inp.write_text(json.dumps(settings))
    env=os.environ|dict(OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',MPLBACKEND='Agg')
    try:
        with (directory/'equilibrium.log').open('w') as log:
            subprocess.run([str(root/'runtime/equilibrium-env/bin/python'),str(root/'worker/equilibrium.py'),str(inp),str(directory)],
                           stdout=log,stderr=subprocess.STDOUT,env=env,timeout=180,check=True)
    except (subprocess.CalledProcessError,subprocess.TimeoutExpired) as exc:
        detail=(directory/'equilibrium.log').read_text()[-3500:]
        raise ValueError('Equilibrium rejected; inspect '+str(directory/'equilibrium.log')+'\n'+detail) from exc
    data=json.loads((directory/'equilibrium.json').read_text())
    if data['geqdsk_sha256']!=hashlib.sha256((directory/'equilibrium.geqdsk').read_bytes()).hexdigest():raise ValueError('Equilibrium export hash mismatch')
    # Normalize to TORAX COCOS11 now; saved config then requires no local path.
    from torax._src.geometry.eqdsk import EQDSKConfig
    g=EQDSKConfig.model_validate(dict(model_name='eqdsk',geometry_file=str(directory/'equilibrium.geqdsk'),
        cocos=7,n_rho=32,last_surface_factor=.95,n_surfaces=100,target_psi_grid_resolution=256))
    cfg=json.loads(g.model_dump_json())
    cfg.pop('geometry_file',None)
    return data,cfg


def initialize_pressure(cfg, eq):
    """Match initial p=ne*Te+ni*Ti for pure Z=1 D/T, SI to keV."""
    import numpy as np
    surfaces=eq['surfaces']
    psi=np.array([0.]+[s['psi_norm'] for s in surfaces])
    rho=np.array([0.]+[s['rho_norm'] for s in surfaces])
    pressure=np.interp(psi,np.linspace(0,1,len(eq['pressure_Pa'])),eq['pressure_Pa'])
    temperature=pressure/(2e20*1.602176634e-16)
    profile={float(r):float(t) for r,t in zip(rho,temperature)}
    cfg['profile_conditions'].update(T_i={0.:profile},T_e={0.:profile},n_e={0.:{0.:1e20,1.:1e20}},
        normalize_n_e=False,n_e_bar_is_f_GW=False,T_i_right_bc=float(temperature[-1]),T_e_right_bc=float(temperature[-1]))
    cfg['plasma_composition']['Z_eff']=1.
