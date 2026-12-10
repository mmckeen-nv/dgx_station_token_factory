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
    assert (len(full), len(guests)) == ((18, 12) if platform == 'linux' else (29, 2))
    chosen = ['hermes-07', 'opencode-03']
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
        workspace = state / 'workers/hermes-07'
        assert {p.name for p in workspace.parent.iterdir()} == set(chosen)
        if platform == 'windows':
            workspace /= 'workspace'
        assert json.loads((workspace / 'inputs/orders.json').read_text())
        subprocess.run([sys.executable, '-m', 'unittest', 'discover', '-s', 'tests'], check=True,
                       cwd=workspace / 'reference')
    print(f'{platform}: {len(full) + len(guests)} workload sources, {len(full)} selectable, '
          f'{len(guests)} guests. Two selected starters seeded and verified.')


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('platform', choices=('linux', 'windows'))
    cli.add_argument('release', type=Path)
    args = cli.parse_args()
    check(args.platform, args.release.resolve())
