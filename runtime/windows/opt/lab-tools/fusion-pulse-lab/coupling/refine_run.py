"""Independently rerun accepted time-dependent geometry at half the transport dt.

No equilibrium changes, temperature resets, worker proposals, or publication.
The all-time check can reject a coarse pass between its original sample times.
"""
import argparse
import json
from pathlib import Path
import numpy as np
from benchmark_coupling import transport, temporal_errors


def refine(root):
    root=Path(root)
    accepted=json.loads((root/'accepted.json').read_text())
    last=accepted['checks'][-1]
    cfg=json.loads((root/'config.json').read_text())
    frames={float(t):v for t,v in json.loads((root/'pressure-frames.json').read_text()).items()}
    cfg['geometry']['eqdsk_data']={float(t):v for t,v in cfg['geometry']['eqdsk_data'].items()}
    cfg['time_step_calculator']['dt']/=2
    fine=transport(cfg)
    coarse=np.load(root/f"transport-{last['sweep']}.npz")
    errors=temporal_errors(fine,sorted(frames),frames)
    energy_error=float(np.max(np.abs(np.interp(coarse['t'],fine['t'],fine['energy'])-coarse['energy'])/np.maximum(abs(coarse['energy']),1)))
    pressure_error=max(float(np.linalg.norm(np.array([np.interp(t,fine['t'],v) for v in fine['pressure'].T])-p)/max(np.linalg.norm(p),1)) for t,p in zip(coarse['t'],coarse['pressure']))
    initial_error=float(abs(fine['energy'][0]-coarse['energy'][0]))
    report=dict(max_pressure_mismatch=max(errors.values()),worst_time_s=max(errors,key=errors.get),
                transport_dt_s=cfg['time_step_calculator']['dt'],max_energy_relative_change=energy_error,
                max_pressure_relative_change=pressure_error,initial_energy_difference_J=initial_error,
                passed=bool(max(errors.values())<.02 and energy_error<.01 and pressure_error<.01 and initial_error<1e-6))
    (root/'refinement.json').write_text(json.dumps(report,indent=2))
    np.savez_compressed(root/'refined-transport.npz',**fine)
    print(json.dumps(report),flush=True)
    if not report['passed']:raise ValueError('Refinement rejected: keep production unchanged')
    return report

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('run',type=Path)
    refine(parser.parse_args().run)
