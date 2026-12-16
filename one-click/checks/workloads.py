"""Exercise packaged workload selection and seeding using disposable worker state."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def check(platform, release):
    assignments = release / 'components/assignments'
    sys.path.insert(0, str(assignments))
    import workloads as tools
    tools.check_release(platform, release)
    rows = tools.catalog()
    full = tools.select(platform, 'all')
    guests = [i for i, row in rows.items() if row['platforms'].get(platform, {}).get('owner') == 'guest']
    assert (len(full), len(guests)) == ((18, 11) if platform == 'linux' else (28, 2))
    assert len(rows) == 30 and 'ubuntu-06' not in rows
    assert rows['cfd-01']['platforms']['linux']['owner'] == 'dedicated'
    chosen = ['hermes-07', 'hermes-08', 'opencode-01', 'opencode-02', 'opencode-03', 'opencode-04']
    for invalid in ('', 'made-up', 'hermes-07,hermes-07', guests[0]):
        try:
            tools.select(platform, invalid)
        except ValueError:
            continue
        raise AssertionError(f'Accepted invalid selection {invalid!r}')
    with tempfile.TemporaryDirectory() as tmp:
        state = Path(tmp)
        roster = [{'id': i} for i in full]
        (state / 'roster.json').write_text(json.dumps({'workers': roster} if platform == 'linux' else roster))
        for _ in range(2):
            tools.install(platform, state, ','.join(chosen))
        if platform == 'linux':
            enabled = [r['id'] for r in json.loads((state / 'roster.json').read_text())['workers']]
        else:
            enabled = json.loads((state / 'enabled-workers.json').read_text())
        assert enabled == chosen
        for worker in ('hermes-07','opencode-01','opencode-02','opencode-04'):
            inputs = state/'workers'/worker/('workspace' if platform=='windows' else '')/'inputs/field-labs'
            assert (inputs/'field.py').is_file() and (inputs/'field.html').is_file()
            # Test only trusted release code, never a generated worker program.
            import importlib.util
            baseline = release/'work/fleet-project-work-20261027/field_baseline.py'
            spec=importlib.util.spec_from_file_location('field_baseline',baseline)
            module=importlib.util.module_from_spec(spec)
            sys.modules[spec.name]=module
            spec.loader.exec_module(module)
            sandbox=state/'benchmark-check'/worker
            sandbox.mkdir(parents=True)
            (sandbox/'field.html').write_bytes((inputs/'field.html').read_bytes())
            script=(inputs/'field.py').read_text().replace("Path('/workspace/deliverables')","Path(__file__).parent")
            (sandbox/'field.py').write_text(script)
            cmd=[sys.executable,str(sandbox/'field.py'),worker,'job-000001','test-run','init']
            subprocess.run(cmd,check=True,stdout=subprocess.PIPE)
            receipt=sandbox/'job-000001/experiment.json'
            before=receipt.read_bytes()
            assert module.starter(worker,'test-run')['score']==json.loads(before)['baseline']['score']
            subprocess.run(cmd,check=True,stdout=subprocess.PIPE)
            assert before==receipt.read_bytes()
        workspace = state / 'workers/hermes-08'
        assert {p.name for p in workspace.parent.iterdir()} == set(chosen)
        if platform == 'windows':
            workspace /= 'workspace'
        assert json.loads((workspace / 'inputs/orders.json').read_text())
        subprocess.run([sys.executable, '-m', 'unittest', 'discover', '-s', 'tests'], check=True,
                       cwd=workspace / 'reference')
    print(f'{platform}: {len(rows)} workload sources, {len(full)} selectable, '
          f'{len(guests)} guests. Four field labs and two starters seeded and verified.')


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('platform', choices=('linux', 'windows'))
    cli.add_argument('release', type=Path)
    args = cli.parse_args()
    check(args.platform, args.release.resolve())
