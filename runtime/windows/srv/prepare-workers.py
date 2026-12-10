"""Seed a fresh WSL fleet from the release's assignments and roster."""
import argparse
import json
import os
import sys
from pathlib import Path

SERVICE = Path('__DGX_SERVICE_ROOT__')
STATE = Path('__DGX_STATE_ROOT__')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('assignments', type=Path, help='Rendered components/assignments directory')
    parser.add_argument("--sandbox-agents", default="all")
    args = parser.parse_args()
    sys.path.insert(0, str(args.assignments.resolve()))
    from workloads import catalog, seed_files, select
    rows = catalog()
    enabled = select("windows", args.sandbox_agents, rows)
    all_workers = json.loads((SERVICE / 'roster-template.json').read_text())
    workers = []
    names = set()
    for row in all_workers:
        ident = row['id']
        if ident in names:
            raise ValueError(f'Duplicate worker {ident}')
        names.add(ident)
        if ident == 'cfd-01':
            continue  # The CFD gateway supplies its own authenticated broker socket.
        brief = (args.assignments / 'briefs' / (ident + '.md')).read_text().strip()
        if not brief:
            raise ValueError(f'Missing assignment for {ident}')
        workers.append((dict(row, task='job-900001'), brief))
    if os.geteuid() != 0:
        raise ValueError('Run as root inside the new WSL distribution to assign sandbox ownership')
    if STATE.exists() and any(STATE.iterdir()):
        raise ValueError(f'Seeding requires an empty worker state directory: {STATE}')
    if (SERVICE / 'fleet' / 'roster.json').exists():
        raise ValueError('An enrolled fleet already exists')
    STATE.mkdir(parents=True, exist_ok=True)
    for worker, brief in workers:
        base = STATE / 'workers' / worker['id']
        for name in ('home', 'logs', 'state', 'workspace/deliverables/job-900001'):
            (base / name).mkdir(parents=True, exist_ok=True)
        for name in ('home', 'workspace', 'workspace/deliverables', 'workspace/deliverables/job-900001'):
            os.chown(base / name, 1000, 1000)
        (base / 'state' / 'commission.txt').write_text(brief + '\n')
        if worker['id'] in enabled:
            seed_files(worker['id'], base / 'workspace', rows)
        if worker['id'] == 'ubuntu-01':
            (base / 'state' / 'windows-guest-owner').touch()

    (STATE / 'enabled-workers.json').write_text(json.dumps(enabled))
    (STATE / 'roster.json').write_text(json.dumps([w for w, _ in workers], indent=2))
    fleet = SERVICE / 'fleet'
    fleet.mkdir(parents=True, exist_ok=True)
    config_dir = SERVICE / 'config'
    config_dir.mkdir(exist_ok=True)
    (config_dir / 'task-names.json').write_bytes((args.assignments / 'config/task-names.json').read_bytes())
    (fleet / 'roster.json').write_text(json.dumps({'workers': [w for w, _ in workers]}, indent=2))
    print(f'Prepared {len(enabled)} WSL assignments and the AEC broker identity')


if __name__ == '__main__':
    main()
