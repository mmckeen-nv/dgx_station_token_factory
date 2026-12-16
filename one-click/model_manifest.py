"""Record a verified, flat GLM snapshot. Trust the original source before using this."""
import argparse
import hashlib
import json
from pathlib import Path
import re


def record(folder):
    target = folder / 'weights.json'
    if target.exists() or target.is_symlink():
        raise ValueError('An existing weights.json will not be replaced')
    index = folder / 'model.safetensors.index.json'
    if index.is_symlink():
        raise ValueError('Supply a standalone snapshot')
    shards = set(json.loads(index.read_bytes())['weight_map'].values())
    if not shards or any(not name.endswith('.safetensors') for name in shards):
        raise ValueError('Expected a sharded safetensors snapshot')
    files = {index.name, 'config.json', 'tokenizer.json'} | shards
    files.update(p.name for p in folder.iterdir()
                 if p.suffix in ('.json', '.jinja', '.model', '.tiktoken') or p.name == 'merges.txt')
    digests = {}
    for name in sorted(files):
        if not re.fullmatch(r'[A-Za-z0-9_-][A-Za-z0-9._-]*', name):
            raise ValueError('Only flat model snapshots are supported')
        source = folder / name
        if source.is_symlink() or not source.is_file():
            raise ValueError('Missing or linked model file ' + name)
        with source.open('rb') as stream:
            digests[name] = hashlib.file_digest(stream, 'sha256').hexdigest()
    data = json.dumps(digests, sort_keys=True, indent=2).encode()
    with target.open('xb') as stream:
        stream.write(data)
    return hashlib.sha256(data).hexdigest()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model', type=Path)
    print(record(parser.parse_args().model))
