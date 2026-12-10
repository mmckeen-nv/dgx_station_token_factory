"""Serve the exact OBJ files in one pinned AEC project in a single transfer."""
import hashlib
import json
import re
from functools import lru_cache

from publication_bundle import aec_assets, clean_path

@lru_cache(maxsize=4)
def project_bytes(catalog, bundle, key):
    with catalog.lock:
        manifest = aec_assets(catalog, bundle)
        source, name, size, _ = catalog.asset(manifest['data/portfolio.json'])
        if name != 'data/portfolio.json' or size > 8 * 1024**2:
            raise ValueError('Invalid AEC portfolio')
        data = json.loads(source.read_bytes())
        project = next((p for p in data['projects'] if p['key'] == key), None)
        if project is None or len(project['inventory']) > 12000:
            raise ValueError('Unknown or oversized AEC project')
        files = {}
        total = 0
        for component in project['inventory']:
            relative = clean_path(component['file'])
            if relative in files:
                continue
            path = 'models/' + key + '/' + relative
            file, name, size, _ = catalog.asset(manifest[path])
            if name != path or not name.lower().endswith('.obj') or not re.fullmatch('[a-f0-9]{64}', file.name):
                raise ValueError('Invalid AEC mesh')
            total += size
            if total > 64 * 1024**2:
                raise ValueError('AEC geometry exceeds project limit')
            files[relative] = (file, size)
    geometry = {}
    for relative, (file, size) in files.items():
        raw = file.read_bytes()
        if len(raw) != size or hashlib.sha256(raw).hexdigest() != file.name:
            raise ValueError('Incomplete AEC geometry')
        geometry[relative] = raw.decode('utf-8')
    return json.dumps(geometry, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
