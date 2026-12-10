"""Validate worker-authored automotive footprints and explicit material routes.
Coordinates and dimensions are integer tiles; tile_m defines physical scale.
This validates spatial feasibility, not industrial safety certification.
"""
from collections import deque

def validate(plan, graph):
    def integer(v, low=0):
        if type(v) is not int or v < low:
            raise ValueError('Expected integer tile coordinate/dimension')
        return v
    width, height = (integer(plan[k], 1) for k in ('width', 'height'))
    if max(width, height) > 512:
        raise ValueError('Grid exceeds 512 tiles')
    if not isinstance(plan.get('tile_m'), (int, float)) or not 0 < plan['tile_m'] <= 10:
        raise ValueError('Explicit tile_m in (0,10] required')
    tiles = plan['tiles']; nodes = graph['nodes']
    ids = [t['id'] for t in tiles]
    node_ids = [n['id'] for n in nodes]
    if len(set(ids)) != len(ids) or len(set(node_ids)) != len(node_ids):
        raise ValueError('Duplicate identity')
    if set(ids) != set(node_ids):
        raise ValueError('Every station/storage/dock needs exactly one footprint')
    occupied, reserved, centers, ports = {}, {}, {}, {}
    def cell(v):
        if len(v) != 2: raise ValueError('Invalid cell')
        x,y = (integer(a) for a in v)
        if x >= width or y >= height: raise ValueError('Cell outside floor')
        return x,y
    for t in tiles:
        key=t['id']; x,y=cell((t['x'],t['y']))
        w,h=(integer(t[k],1) for k in ('w','h'))
        rotation=t.get('rotation',0)
        if rotation not in (0,90,180,270): raise ValueError('Invalid rotation')
        if rotation in (90,270): w,h=h,w
        if x+w>width or y+h>height: raise ValueError('Footprint outside floor')
        clearance=integer(t.get('clearance',0))
        if x-clearance<0 or y-clearance<0 or x+w+clearance>width or y+h+clearance>height:
            raise ValueError('Required clearance extends outside floor')
        for xx in range(x,x+w):
            for yy in range(y,y+h):
                if (xx,yy) in occupied: raise ValueError(f'{key} overlaps {occupied[xx,yy]}')
                occupied[xx,yy]=key
        for xx in range(x-clearance,x+w+clearance):
            for yy in range(y-clearance,y+h+clearance):
                reserved.setdefault((xx,yy),set()).add(key)
        ports[key]=set(map(cell,t.get('ports',[])))
        if not ports[key]: raise ValueError(f'{key} needs material access ports')
        for px,py in ports[key]:
            if not ((px in (x-1,x+w) and y<=py<y+h) or (py in (y-1,y+h) and x<=px<x+w)):
                raise ValueError(f'Ports must adjoin footprint exterior: {key} port {(px,py)}, footprint x={x}, y={y}, width={w}, height={h}')
        centers[key]=[(x+w/2)*plan['tile_m'],(y+h/2)*plan['tile_m']]
    buildings=plan.get('buildings',[])
    if not isinstance(buildings,list) or len(buildings)>256:
        raise ValueError('buildings must be a list with at most 256 halls or yards')
    assigned={};rectangles={};tiles_by_id={tile['id']:tile for tile in tiles}
    for building in buildings:
        if not isinstance(building,dict):raise ValueError('A building must declare its footprint and stations')
        key=building.get('id')
        if not isinstance(key,str) or not key.strip() or key in rectangles:raise ValueError('Unique building id required')
        if not isinstance(building.get('name'),str) or not building['name'].strip():raise ValueError('Building name required')
        x,y=(integer(building.get(k)) for k in ('x','y'))
        w,h=(integer(building.get(k),1) for k in ('w','h'))
        if x+w>width or y+h>height:raise ValueError(f'Building {key} outside site boundary')
        if any(x<bx+bw and bx<x+w and y<by+bh and by<y+h for bx,by,bw,bh in rectangles.values()):
            raise ValueError(f'Overlapping building footprints: {key}')
        rectangles[key]=(x,y,w,h)
        stations=building.get('stations')
        if not isinstance(stations,list):raise ValueError(f'Declare station membership for building {key}')
        for station in stations:
            if not isinstance(station,str) or station not in tiles_by_id or station in assigned:
                raise ValueError(f'Unknown or duplicate station assignment in {key}')
            tile=tiles_by_id[station];tw,th=tile['w'],tile['h']
            if tile.get('rotation',0) in (90,270):tw,th=th,tw
            if not (x<=tile['x'] and y<=tile['y'] and tile['x']+tw<=x+w and tile['y']+th<=y+h):
                raise ValueError(f'Station {station} extends outside building {key}')
            assigned[station]=key
    # The operator's multi-shop automotive campus requires physically separate
    # feeder lines. Keep legacy linear floors valid until halls are submitted.
    shops={node.get('shop') for node in nodes}
    if buildings and {'paint','chassis','marriage','battery_inspection'}<=shops:
        bounds=[]
        for tile in tiles:
            w,h=tile['w'],tile['h']
            if tile.get('rotation',0) in (90,270):w,h=h,w
            bounds.append((tile['x'],tile['y'],tile['x']+w,tile['y']+h))
        on_one_row=max(b[1] for b in bounds)<min(b[3] for b in bounds)
        on_one_column=max(b[0] for b in bounds)<min(b[2] for b in bounds)
        if on_one_row or on_one_column:
            raise ValueError('Automotive campus places every station on one line. Separate the body/paint and battery/chassis branches physically before they meet at final assembly.')
    for station,tile in tiles_by_id.items():
        tw,th=tile['w'],tile['h']
        if tile.get('rotation',0) in (90,270):tw,th=th,tw
        for key,(bx,by,bw,bh) in rectangles.items():
            if tile['x']<bx+bw and bx<tile['x']+tw and tile['y']<by+bh and by<tile['y']+th and assigned.get(station)!=key:
                raise ValueError(f'Station {station} intersects an unassigned hall {key}')
    for c,owner in occupied.items():
        if reserved[c]-{owner}: raise ValueError('Footprint violates another cell clearance')
    aisles=set(map(cell,plan['aisles']))
    crossed=aisles & occupied.keys()
    if crossed:
        examples={}
        for point in sorted(crossed):
            examples.setdefault(occupied[point], point)
        raise ValueError('Aisle crosses equipment/storage: '+', '.join(f'{station} at {point}' for station,point in list(examples.items())[:8]))
    exits=set(map(cell,plan['exits']))
    if not exits or not exits<=aisles: raise ValueError(f'Exits must connect to aisles; disconnected: {sorted(exits-aisles)[:8]}')
    seen=set(exits); queue=deque(exits)
    while queue:
        x,y=queue.popleft()
        for c in ((x+1,y),(x-1,y),(x,y+1),(x,y-1)):
            if c in aisles and c not in seen: seen.add(c);queue.append(c)
    if any(not p<=seen for p in ports.values()): raise ValueError('Station access has no aisle path to an exit')
    edges=graph['edges']; routes=plan['routes']
    edge_keys=[(e['from'],e['to'],e['item']) for e in edges]
    route_keys=[(e['from'],e['to'],e['item']) for e in routes]
    if len(set(edge_keys))!=len(edge_keys) or len(set(route_keys))!=len(route_keys):
        raise ValueError('Duplicate material edge or tile route; (from, to, item) must be unique')
    if set(edge_keys)!=set(route_keys):
        def examples(keys):
            return ', '.join(f'{a} -> {b} ({item})' for a,b,item in sorted(keys)[:3])
        missing=set(edge_keys)-set(route_keys)
        orphan=set(route_keys)-set(edge_keys)
        raise ValueError(f'Each material edge requires one explicit route. {len(missing)} network edges lack floor.routes: {examples(missing)}. {len(orphan)} floor.routes lack network.edges: {examples(orphan)}.')
    for r in routes:
        if r['from'] not in ports or r['to'] not in ports: raise ValueError('Unknown route endpoint')
        cells=list(map(cell,r['cells']))
        if not cells or cells[0] not in ports[r['from']] or cells[-1] not in ports[r['to']]:
            raise ValueError(f"Route {r['from']} -> {r['to']} ({r['item']}) endpoints {cells[:1]} / {cells[-1:]} must match declared ports {sorted(ports[r['from']])} / {sorted(ports[r['to']])}")
        if any(c not in aisles for c in cells): raise ValueError('Route leaves legal aisles')
        if any(abs(a[0]-b[0])+abs(a[1]-b[1])!=1 for a,b in zip(cells,cells[1:])):
            raise ValueError('Route jumps or cuts corners')
    return {'valid':True,'centers_m':centers,'stations':len(tiles),'routes':len(routes)}
