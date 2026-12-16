"""Check two rendered releases against each other, without contacting either Station."""
import json
from pathlib import Path
import runpy
import sys


def check(linux, windows):
    roster = json.loads((linux / 'components/assignments/catalog.json').read_text())
    assert roster == json.loads((windows / 'components/assignments/catalog.json').read_text())
    assert len(roster) == 30 and 'cfd-01' in roster and 'ubuntu-06' not in roster
    assert all(set(row['platforms']) == {'linux', 'windows'} for row in roster.values())
    dashboard = Path('work/sphere-dashboard/public')
    for name in ['live-work.js','warehouse-floor.html','result-preview.js','work-controls.js','fusion-worker.html','architecture.css']:
        assert (linux/dashboard/name).read_bytes() == (windows/'srv/source/snapshot'/dashboard/name).read_bytes(), name
    for station, root in [('linux',linux), ('windows',windows/'srv/source/snapshot')]:
        ui=(root/dashboard/'index.html').read_text()
        assert f'data-station="{station}"' in ui
        assert 'function launch(id)' in ui and 'viewMode(1)' in ui
        assert '/warehouse-floor.html' in ui and '/live-work.js' in ui
        assert '/sphere.js' not in ui and not (root/dashboard/'sphere.js').exists()
        agents=json.loads(ui.split('const roster=',1)[1].split(';</script>',1)[0])
        assert len(agents)==30 and {r[0] for r in agents}==set(roster)
    for model in ['automotive-factory/engine.py','automotive-factory/business.py',
                  'automotive-factory/campus_draft.py','automotive-factory/automotive-live.html',
                  'fusion-pulse-lab/worker/pulse.py','fusion-pulse-lab/worker/burn.py',
                  'fusion-pulse-lab/coupling/pressure_profile.py','fusion-pulse-lab/coupling/staged_bridge.py',
                  'fusion-pulse-lab/worker/exhaust.py','fusion-pulse-lab/coupling/presentation/equilibrium_orbits.py',
                  'fusion-pulse-lab/worker/fusion_receipt.py','fusion-pulse-lab/presentation/equilibrium_orbits.py']:
        assert (linux/'work'/model).read_bytes() == (windows/'opt/lab-tools'/model).read_bytes(), model
    for name in ['check_mesh.py','solve_summary.py','compare_pressure.py','media-manifest.json']:
        assert (linux/'work/airfoil-lab/tools'/name).read_bytes() == (windows/'components/guests/windows-cfd-pilot'/name).read_bytes(), name
    code=linux/'work/flint-beam-routing-20261027/swarm_pacing.py'
    assert code.read_bytes() == (windows/'opt/swarm_pacing.py').read_bytes()
    scheduler=runpy.run_path(str(code))
    assert set(roster)==set(scheduler['WORKERS'])
    for gap in (0.35,0.12):
        reserve=scheduler['reserve']
        phases={round(reserve({},w,0,gap),6) for w in roster}
        assert len(phases)==len(roster)
        state={}
        for at in (10,11,150,1):
            slots=[reserve(state,w,at,gap) for w in reversed(roster)]
            assert all(y-x >= gap-1e-7 for x,y in zip(slots,slots[1:]))
            assert slots[-1] < at + gap*len(roster)*3
    print('Verified 30 common assignments, shared viewers, solver sources and staggered admissions.')


if __name__=='__main__':
    check(*map(Path,sys.argv[1:]))
