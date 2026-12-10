"""Expose geometry changes in the factory worker's uncommissioned experiment."""
import hashlib
import json
from pathlib import Path

from engine import validate_plan


def review(folder, plan, state):
    try:
        options = []
        for name in ('automotive-plan-successor.json', 'connected-proposal.json'):
            path = Path(folder) / name
            if not path.is_symlink() and path.is_file():
                options.append((path.stat().st_mtime_ns, name, path))
        if not options:
            return None
        file = max(options)[2]
        meta = file.stat()
        if not 0 < meta.st_size <= 8 * 1024 * 1024:
            return None
        key = [3, file.name, state['layout'], meta.st_mtime_ns, meta.st_size]
        cached = state.get('_proposal_review', {})
        if cached.get('key') == key:
            return cached.get('result')
        raw = file.read_bytes()
        candidate = json.loads(raw.decode('utf-8-sig'))
        def footprints(p):
            result = {}
            for tile in p['floor']['tiles']:
                x,y,w,h = (tile[k] for k in ('x','y','w','h'))
                if tile.get('rotation') in (90,270):
                    w,h=h,w
                result[tile['id']] = [x,y,w,h]
            return result
        old,new = footprints(plan),footprints(candidate)
        stations = [{'id': k, 'previous': old.get(k), 'current': new.get(k)}
                    for k in sorted(old.keys() | new.keys()) if old.get(k) != new.get(k)]
        def routes(p):
            return {(r['from'],r['to'],r['item']):tuple(map(tuple,r['cells'])) for r in p['floor']['routes']}
        before,after = routes(plan),routes(candidate)
        changed = sum(before.get(k) != after.get(k) for k in before.keys() | after.keys())
        result = None
        if stations or changed:
            try:
                validate_plan(candidate)
                issue = None
            except (KeyError, TypeError, ValueError, IndexError) as exc:
                issue = str(exc)[:400]
            result = {'file':file.name, 'source_sha256':hashlib.sha256(raw).hexdigest(),
                      'compared_to':state['layout'],'station_changes':stations[:128],
                      'route_changes':changed,'validation_issue':issue}
        state['_proposal_review'] = {'key':key,'result':result}
        return result
    except (OSError, ValueError, TypeError, KeyError, IndexError):
        return None
