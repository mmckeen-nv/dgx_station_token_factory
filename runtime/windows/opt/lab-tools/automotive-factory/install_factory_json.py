"""Accept structured JSON from Windows-01 inside its existing Hermes write_file path."""
import ast
import json
import os
from pathlib import Path
import tempfile


def factory_json_args(args):
    import json
    from pathlib import Path

    if not isinstance(args.get('content'), (dict, list)) or not isinstance(args.get('path'), str):
        return args
    root = Path('C:/Swarm/work/windows-01').resolve()
    path = Path(args['path']).resolve()
    if path.suffix.lower() != '.json' or not path.is_relative_to(root) or ':' in str(path.relative_to(root)):
        return args
    return dict(args, content=json.dumps(args['content'], ensure_ascii=False, allow_nan=False, indent=2) + '\n')


def patched(text):
    marker = '    if not isinstance(args["content"], str):'
    updated = '    args = factory_json_args(args)\n' + marker
    if updated in text:
        return text
    if text.count(marker) != 1:
        raise ValueError('Unknown Hermes write_file boundary')
    tree = ast.parse(text)
    handler = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and
                   marker in ast.get_source_segment(text, node))
    # Keep the original path guard, overwrite controls, write implementation and recorder.
    own = Path(__file__).read_text(encoding='utf-8')
    helper = next(node for node in ast.parse(own).body if isinstance(node, ast.FunctionDef) and node.name == 'factory_json_args')
    lines = text.replace(marker, updated).splitlines(keepends=True)
    lines.insert(handler.lineno - 1, ast.get_source_segment(own, helper) + '\n\n\n')
    return ''.join(lines)


def main():
    state = Path('/home/worker/factory-state')
    load = lambda name: json.loads((state/name).read_text(encoding='utf-8-sig'))
    if load('instance.json')['id'] != 'windows-01' or not load('control.json')['enabled'] or load('control.json')['human_control']:
        raise RuntimeError('Factory worker unavailable for maintenance')
    home = Path(os.environ['LOCALAPPDATA'])/'hermes'
    targets = [home/'hermes-agent/tools/file_tools.py', *home.glob('installs/*/environments/*/workspace/tools/file_tools.py')]
    if len(targets) != 2:
        raise RuntimeError('Expected the pinned and launcher copies of the worker runtime')
    for path in targets:
        text = path.read_text(encoding='utf-8')
        replacement = patched(text)
        compile(replacement, str(path), 'exec')
        if replacement != text:
            import stat
            path.chmod(stat.S_IWRITE | stat.S_IREAD)
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as out:
                out.write(replacement)
            os.replace(out.name, path)
    workspace = Path('C:/Swarm/work/windows-01')
    with tempfile.TemporaryDirectory(dir=workspace) as d:
        p = Path(d)/'serialization-check.json'
        sample = dict(check=['geometry', 0, True])
        p.write_text(factory_json_args(dict(path=str(p), content=sample))['content'], encoding='utf-8')
        assert json.loads(p.read_text(encoding='utf-8')) == sample
        outside = dict(path=str(state/'control.json'), content=sample)
        assert factory_json_args(outside) is outside
    (state/'factory-json-writer-receipt.json').write_text(json.dumps(dict(patched=len(targets), roundtrip=True)),encoding='utf-8')


if __name__ == '__main__':
    main()
