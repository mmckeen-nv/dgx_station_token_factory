"""Stage the exact scientific inputs used by the workers in an operator-owned data directory."""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import tempfile
import urllib.request

FILES = {'esol': 'esol.csv', 'terrain': 'N37W123.hgt'}


def stage(group, directory, source_directory=None):
    pin = json.loads((Path(__file__).resolve().parent / 'starters' / group / 'inputs/source.json').read_text())
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / FILES[group]
    if target.exists():
        if hashlib.sha256(target.read_bytes()).hexdigest() != pin['sha256']:
            raise ValueError(f'Existing file has a different digest: {target}')
        return target
    maximum = pin.get('bytes', 2 << 20)
    digest = hashlib.sha256()
    count = 0
    with tempfile.NamedTemporaryFile(dir=directory, delete=False) as output:
        tmp = Path(output.name)
        try:
            source = ((source_directory / target.name).open('rb') if source_directory is not None
                      else urllib.request.urlopen(pin['source'], timeout=90))
            with source as response:
                compressed = source_directory is None and pin.get('compression') == 'gzip'
                stream = gzip.GzipFile(fileobj=response) if compressed else response
                with stream:
                    while block := stream.read(65536):
                        count += len(block)
                        if count > maximum:
                            raise ValueError('Input exceeds the pinned size limit')
                        digest.update(block)
                        output.write(block)
            if digest.hexdigest() != pin['sha256']:
                raise ValueError(f'Public download differs from the deployed {group} input')
            output.flush()
            os.chmod(tmp, 0o644)
            os.link(tmp, target)
        finally:
            tmp.unlink(missing_ok=True)
    return target


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('group', choices=FILES)
    parser.add_argument('directory', type=Path)
    args = parser.parse_args()
    print(stage(args.group, args.directory))
