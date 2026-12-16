"""Read or seed the versioned Linux install media. No deployment or service changes."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile

VERSION = 'linux-20261112'
LOCK = '4726581fe651ec9877087c76250c50f4e806ac5c1ebb582977ebd744b61b1587'
BLOCK = 4 << 20


def index(path, lock=LOCK):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != lock:
        raise ValueError('Wrong release manifest')
    manifest = json.loads(data)
    if manifest.get('models_included') is not False or manifest.get('missing') or not manifest['files']:
        raise ValueError('Expected complete dependency media without model weights')
    for key in manifest['files']:
        if not key or key.startswith('/') or '\\' in key or any(
                part in ('.', '..', '') for part in key.split('/')):
            raise ValueError('Unsafe manifest path')
    return manifest['files']


def safe(directory, key):
    path = directory
    for piece in key.split('/'):
        path = path / piece
        if path.is_symlink():
            raise ValueError('Links are not allowed in the media tree')
    return path


def check(path, record, out=None):
    if not path.is_file() or path.stat().st_size != record['bytes']:
        raise ValueError('Missing or truncated media file: ' + path.name)
    h = hashlib.sha256()
    with path.open('rb') as source:
        for block in iter(lambda: source.read(BLOCK), b''):
            h.update(block)
            if out is not None:
                out.write(block)
    if h.hexdigest() != record['sha256']:
        raise ValueError('SHA-256 mismatch: ' + path.name)


def publish(source, dest, record):
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        check(dest, record)
        return
    with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as writer:
        part = Path(writer.name)
        try:
            check(source, record, writer)
            writer.flush()
            os.fsync(writer.fileno())
        except BaseException:
            writer.close()
            part.unlink(missing_ok=True)
            raise
    try:
        check(part, record)
        part.replace(dest)
    finally:
        part.unlink(missing_ok=True)


def media(directory, source=None, lock=LOCK):
    # Require an existing parent so a missing mount cannot fill the boot volume.
    directory = directory.resolve(strict=True)
    target = safe(directory, VERSION)
    base = source.resolve(strict=True) if source else target
    manifest = safe(base, 'manifest.json')
    if source and not manifest.exists():
        manifest=safe(base.parent,'release-manifest.json')
    records = index(manifest, lock)
    total = 0
    for name, record in records.items():
        path = safe(target, name)
        if source:
            publish(safe(base, name), path, record)
        else:
            check(path, record)
        total += record['bytes']
    if source:
        publish(manifest, safe(target, 'manifest.json'),
                dict(bytes=manifest.stat().st_size, sha256=lock))
    return dict(files=len(records), bytes=total, manifest=lock)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path, help='Existing mounted install-media folder')
    parser.add_argument('--seed', type=Path, help='Original full kit payload directory')
    args = parser.parse_args()
    print(json.dumps(media(args.directory, args.seed)))
