"""Verify package contents before running a plan, site hooks, or deployment."""
import hashlib
import json
from pathlib import Path


def verify_release(root,platform):
    root=Path(root)
    lock=json.loads((root/'release-lock.json').read_text())
    if lock['platform']!=platform or lock['schema']!=1:
        raise ValueError('Wrong deployment package')
    for name,digest in lock['files'].items():
        p=root/name
        if not p.resolve().is_relative_to(root.resolve()) or not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest()!=digest:
            raise ValueError('Mixed or missing release file: '+name)
    return lock['release']
