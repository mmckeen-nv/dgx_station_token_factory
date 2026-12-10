"""Inspect one worker-authored site drawing without applying it to the live floor."""
import hashlib
import json
import os
import re
import stat
import importlib.util
from itertools import groupby

from pathlib import Path
import layout_rules

_ROUTER_PATH = Path(__file__).resolve().parent / 'worker-tools' / 'route_tiles.py'
_spec = importlib.util.spec_from_file_location('factory_campus_router', _ROUTER_PATH)
_router = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_router)

def rectangles_equal(a, b):
    def normalized(floor):
        tiles = [(t['id'], t['x'], t['y'], t['w'], t['h'], t.get('rotation', 0),
                  sorted(map(tuple, t.get('ports', [])))) for t in floor['tiles']]
        halls = [(h['id'], h['name'], h['x'], h['y'], h['w'], h['h'],
                  sorted(h['stations'])) for h in floor.get('buildings', [])]
        return (floor['width'], floor['height'], sorted(tiles), sorted(halls),
                set(map(tuple, floor.get('aisles', []))), set(map(tuple, floor['exits'])))
    return normalized(a) == normalized(b)

def summarize(design, plan):
    active = plan['floor']
    places, halls, roads = design['placements'], design['buildings'], design['roads']
    tiles = {t['id']: t for t in active['tiles']}
    if set(places) != set(tiles):
        raise ValueError('Station placements do not match the current network')
    if not isinstance(halls, list) or not 1 <= len(halls) <= 256 or not isinstance(roads, list) or len(roads) > 1024:
        raise ValueError('Invalid campus building or road collection')
    width, height = design['width'], design['height']
    if not all(type(v) is int and 1 <= v <= 512 for v in (width, height)):
        raise ValueError('Invalid campus dimensions')
    for start, end in roads:
        x, y = start
        u, v = end
        if not all(type(n) is int for n in (x, y, u, v)) or not (0 <= x < width and 0 <= u < width and 0 <= y < height and 0 <= v < height):
            raise ValueError('Road endpoint lies outside the site')
        if x != u and y != v and design.get('road_routing','straight') == 'straight':
            raise ValueError('Road is not orthogonal')
    drawn_tiles = []
    for key, t in tiles.items():
        placement = places[key]
        drawn = {**t, **{k:placement[k] for k in ('x','y','w','h','rotation','ports') if k in placement}}
        if not all(type(drawn[k]) is int and 0 <= drawn[k] <= 512 for k in ('x','y','w','h')):
            raise ValueError('Invalid station rectangle')
        drawn_tiles.append(drawn)
    for hall in halls:
        if not (isinstance(hall, dict) and isinstance(hall.get('name'),str)
                and isinstance(hall.get('id'),str) and isinstance(hall.get('stations'),list)
                and all(type(hall.get(k)) is int and 0 <= hall[k] <= 512 for k in ('x','y','w','h'))):
            raise ValueError('Invalid production hall')
    floor = dict(width=width,height=height,tile_m=active['tile_m'],tiles=drawn_tiles,buildings=halls,
                 aisles=[],exits=design['exits'],routes=[])
    # Use the same road compiler and commissioning rules as Hermes. An invalid
    # drawing remains inspectable with that exact error and its authored boundaries.
    problem = None
    try:
        _router.apply_campus({'floor':floor, 'network':plan['network']}, design)
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        problem = str(exc)[:400]
    if floor['aisles'] and rectangles_equal(floor, active):
        return None
    if floor['aisles']:
        segments = []
        for y, cells in groupby(sorted(floor['aisles'], key=lambda p:(p[1],p[0])), key=lambda p:p[1]):
            for _, run in groupby(enumerate(p[0] for p in cells), key=lambda a:a[1]-a[0]):
                xs = [value for _,value in run]
                segments.append([[xs[0],y],[xs[-1],y]])
        roads = segments
    elif design.get('road_routing') == 'avoid_footprints':
        roads = []
    floor.pop('aisles')
    floor.pop('routes')
    floor['roads'] = roads
    return {'floor': floor, 'spatial_error': problem}

_DRAFT_NAME = re.compile(r'campus-design(?:-v([0-9]+))?\.json')

def read_latest_windows(folder):
    # Resolve and validate the opened Windows handle before reading bytes.
    import ctypes, msvcrt
    folder=Path(folder).absolute()
    if any(p.is_symlink() or p.is_junction() for p in [folder,*folder.parents]):return None
    candidates=[]
    for entry in folder.iterdir():
        match=_DRAFT_NAME.fullmatch(entry.name)
        if not match or entry.is_symlink() or entry.is_junction():continue
        meta=entry.stat(follow_symlinks=False)
        if stat.S_ISREG(meta.st_mode) and meta.st_size<=512_000:candidates.append(((meta.st_mtime_ns,int(match[1] or 0),entry.name),meta,entry))
    if not candidates:return None
    order,meta,entry=max(candidates,key=lambda row:row[0])
    with entry.open('rb') as stream:
        kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        fn=kernel.GetFinalPathNameByHandleW
        fn.argtypes=[ctypes.c_void_p,ctypes.c_wchar_p,ctypes.c_uint32,ctypes.c_uint32];fn.restype=ctypes.c_uint32
        buf=ctypes.create_unicode_buffer(32768)
        length=fn(msvcrt.get_osfhandle(stream.fileno()),buf,len(buf),0)
        if not length or length>=len(buf):return None
        final=buf.value
        if final.startswith('\\\\?\\'):final=final[4:]
        if os.path.normcase(final)!=os.path.normcase(str(entry)):return None
        def identity(st):return st.st_dev,st.st_ino,st.st_mtime_ns,st.st_size
        if identity(os.fstat(stream.fileno()))!=identity(meta):return None
        raw=stream.read(512_001)
        if len(raw)!=meta.st_size or identity(os.fstat(stream.fileno()))!=identity(meta):return None
        return entry.name,raw

def read_latest(folder: Path):
    if os.name=="nt":return read_latest_windows(folder)
    folder_fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        winner = None
        with os.scandir(folder_fd) as entries:
            for entry in entries:
                match = _DRAFT_NAME.fullmatch(entry.name)
                if not match:
                    continue
                meta = entry.stat(follow_symlinks=False)
                if not stat.S_ISREG(meta.st_mode):
                    continue
                order = (meta.st_mtime_ns, int(match[1] or 0), entry.name)
                if winner is None or order > winner[0]:
                    winner = (order, meta)
        if winner is None:
            return None
        order, meta = winner
        name = order[2]
        if meta.st_size > 512_000:
            return None
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder_fd)
        with os.fdopen(fd, 'rb') as stream:
            def identity(st):
                return st.st_dev, st.st_ino, st.st_mtime_ns, st.st_size
            if identity(os.fstat(fd)) != identity(meta):
                return None
            raw = stream.read(512_001)
            if len(raw) != meta.st_size or identity(os.fstat(fd)) != identity(meta):
                return None
            return name, raw
    finally:
        os.close(folder_fd)

def review(folder: Path, plan, state):
    try:
        snapshot = read_latest(folder)
    except OSError:
        snapshot = None
    if snapshot is None:
        state.pop('_campus_review', None)
        return None
    name, raw = snapshot
    rev = hashlib.sha256(raw).hexdigest()
    rule_version = hashlib.sha256(Path(layout_rules.__file__).read_bytes()+_ROUTER_PATH.read_bytes()).hexdigest()
    key = ['commission-geometry-v3',rule_version,state.get('layout'),name,rev]
    cached = state.get('_campus_review', {})
    if cached.get('key') == key:
        return cached.get('draft')
    try:
        draft = summarize(json.loads(raw.decode('utf-8-sig')),plan)
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, OverflowError, RecursionError):
        draft = None
    if draft:
        draft.update(source=name,source_sha256=rev)
    state['_campus_review'] = dict(key=key,draft=draft)
    return draft
