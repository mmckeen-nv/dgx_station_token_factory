"""Inspect the shipped assignments and seed an offline, installer-owned fleet."""
import argparse
import json
import os
from pathlib import Path
import shutil
import tempfile

BASE = Path(__file__).resolve().parent


def catalog():
    return json.loads((BASE / 'catalog.json').read_text())


def select(platform, setting, entries=None):
    rows = catalog() if entries is None else entries
    eligible = [i for i, row in rows.items()
                if row['platforms'].get(platform, {}).get('owner') == 'sandbox']
    if setting == 'all':
        return eligible
    if not isinstance(setting, str):
        raise ValueError('sandbox_agents must be all or comma-separated sandbox IDs')
    ids = [item.strip() for item in setting.split(',')]
    if len(set(ids)) != len(ids) or not all(i in eligible for i in ids):
        raise ValueError(f'Invalid or repeated sandbox ID. Choices for {platform}: {", ".join(eligible)}')
    return ids


def check_release(platform, root):
    for ident, row in catalog().items():
        spec = row['platforms'].get(platform)
        if not spec:
            continue
        paths = [spec.get('brief', row['brief']), *spec['sources']]
        if row['starter']:
            paths.append('components/assignments/starters/' + row['starter'])
        for name in paths:
            path = Path(name)
            if path.is_absolute() or '..' in path.parts:
                raise ValueError(f'Invalid workload path for {ident}: {name}')
            if platform == 'windows' and path.parts[0] == 'work':
                path = Path('srv/source/snapshot') / path
            if not (root / path).exists():
                raise ValueError(f'{ident} is missing {path} in the {platform} release')


def seed_files(ident, workspace, rows):
    group = rows[ident]['starter']
    source = BASE / 'starters' / group if group else None
    files = [(src, src.relative_to(source)) for src in sorted(source.rglob('*')) if src.is_file()
             and '__pycache__' not in src.parts] if source else []
    brief = BASE / 'briefs' / (ident + '.md')
    if brief.is_file():
        files.append((brief, Path('inputs/STANDING-BRIEF.md')))
    if any('components/field-labs' in side['sources'] for side in rows[ident]['platforms'].values()):
        for name in ('field.py', 'field.html'):
            files.append((BASE.parent/'field-labs'/name, Path('inputs/field-labs')/name))
    if group:
        files.append((brief, Path('inputs/PROJECT.md')))
    for src, rel in files:
        dest = workspace / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.is_file():
            # Original platform media can supply a specialized version of the same fixture.
            continue
        with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as tmp:
            name = Path(tmp.name)
        try:
            shutil.copyfile(src, name)
            name.chmod(0o644)
            os.replace(name, dest)
        finally:
            name.unlink(missing_ok=True)


def install(platform, state, setting, data_source=None):
    rows = catalog()
    ids = select(platform, setting, rows)
    roster_path = state / 'roster.json'
    roster = json.loads(roster_path.read_text())
    workers = roster['workers'] if platform == 'linux' else roster
    available = {item['id'] for item in workers}
    if missing := set(ids) - available:
        raise ValueError(f'Selected workers missing from enrolled roster: {sorted(missing)}')
    for ident in ids:
        workspace = state / 'workers' / ident
        if platform == 'windows':
            workspace /= 'workspace'
        seed_files(ident, workspace, rows)
        group = rows[ident]['starter']
        if platform == 'windows' and data_source is not None and group in ('esol', 'terrain'):
            from fetch_inputs import stage
            media = None if data_source == 'public' else Path(data_source)
            stage(group, workspace / 'data', media)

    if platform == 'linux':
        if setting == 'all':
            return
        dest = roster_path
        value = dict(roster, workers=[row for row in workers if row['id'] in ids])
    else:
        dest = state / 'enabled-workers.json'
        value = ids
    with tempfile.NamedTemporaryFile(dir=dest.parent, mode='w', delete=False) as tmp:
        json.dump(value, tmp, indent=2)
        tmp.write('\n')
    os.replace(tmp.name, dest)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('platform', choices=('linux', 'windows'))
    parser.add_argument('--sandbox-agents', default='all')
    parser.add_argument('--data-source', help='public or a local directory of verified scientific input files')
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--check-release', type=Path)
    action.add_argument('--install', type=Path, help='Offline fleet state root of a new installation')
    args = parser.parse_args()
    if args.check_release:
        check_release(args.platform, args.check_release)
    elif args.install:
        install(args.platform, args.install, args.sandbox_agents, args.data_source)
    else:
        print('\n'.join(select(args.platform, args.sandbox_agents)))
