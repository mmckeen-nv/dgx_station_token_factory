"""Inspect a 2D SU2 airfoil mesh without modifying it or choosing a design."""
import argparse
import hashlib
import json
import math
import statistics
from pathlib import Path


def cell_area(vertices):
    x0, y0 = vertices[0]
    return sum((x1-x0)*(y2-y0) - (x2-x0)*(y1-y0)
               for (x1,y1), (x2,y2) in zip(vertices[1:],vertices[2:])) / 2


def contains(vertices, x, y):
    # Even/odd crossings also handle concave quads.
    inside = False
    for (x1,y1), (x2,y2) in zip(vertices, vertices[1:] + vertices[:1]):
        if (y1 > y) != (y2 > y) and x < x1 + (y-y1)*(x2-x1)/(y2-y1):
            inside = not inside
    return inside


def inspect_section(path):
    """Check one ordered 2D airfoil perimeter in its original coordinate system."""
    vertices = []
    for number, line in enumerate(path.read_text(encoding='utf-8-sig').splitlines(), 1):
        fields = line.partition('#')[0].replace(',', ' ').split()
        if not fields:
            continue
        try:
            x, y = map(float, fields)
        except ValueError:
            if not vertices and fields[0][0] not in '+-.0123456789':
                continue  # Optional title or column names.
            raise ValueError(f'Expected an x y pair on line {number}')
        if not (math.isfinite(x) and math.isfinite(y)):
            raise ValueError(f'Non-finite coordinate on line {number}')
        vertices.append((x, y))
    if len(vertices) > 1 and vertices[0] == vertices[-1]:
        vertices.pop()
    if len(vertices) < 3:
        raise ValueError('Expected at least three perimeter vertices')

    def orient(a, b, c):
        return (b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0])

    perimeter = list(zip(vertices, vertices[1:] + vertices[:1]))
    zero_length = [i for i, (a, b) in enumerate(perimeter) if a == b]
    # A repeated cusp point makes a zero-length mesh edge, but is not itself a crossing.
    edges = [(i, a, b) for i, (a, b) in enumerate(perimeter) if a != b]
    crossings = []
    # Sweep by the left bound so fine sections do not require every edge pair.
    ordered = sorted((min(a[0], b[0]), max(a[0], b[0]), i) for i, (_, a, b) in enumerate(edges))
    for k, (left, right, i) in enumerate(ordered):
        original_i, a, b = edges[i]
        for n in range(k+1, len(ordered)):
            next_left, next_right, j = ordered[n]
            if next_left > right:
                break
            if abs(i-j) in (1, len(edges)-1):
                continue
            original_j, c, d = edges[j]
            if max(min(a[1], b[1]), min(c[1], d[1])) > min(max(a[1], b[1]), max(c[1], d[1])):
                continue
            if orient(a,b,c)*orient(a,b,d) <= 0 and orient(c,d,a)*orient(c,d,b) <= 0:
                crossings.append({'edges': [original_i, original_j], 'xRange': [next_left, min(right, next_right)]})
    area = abs(cell_area(vertices))
    # Sample the actual perimeter in its input chord axes, including the aft
    # section where a malformed closing edge can still form a valid polygon.
    x_min, x_max = min(x for x,_ in vertices), max(x for x,_ in vertices)
    chord = x_max-x_min
    samples = []
    for percent in range(1,100):
        x = x_min + percent*chord/100
        ordinates = []
        for (xa,ya),(xb,yb) in perimeter:
            if min(xa,xb) <= x < max(xa,xb):
                ordinates.append(ya+(yb-ya)*(x-xa)/(xb-xa))
        if len(ordinates) == 2:
            low, high = sorted(ordinates)
            samples.append((percent/100, (high-low)/chord, (low+high)/(2*chord)))
    measures = {}
    if samples:
        thickest = max(samples,key=lambda item:item[1])
        measures = {"chordX":chord, "peakThicknessOverChord":thickest[1],
                    "peakThicknessAtXOverChord":thickest[0],
                    "aftThicknessAt99PercentChord":next((t for x,t,y in samples if x==.99),None),
                    "sampledStations":len(samples)}
    return {'valid': bool(area and not (crossings or zero_length)), 'points': len(vertices),
            'area': area, 'selfIntersections': crossings, 'zeroLengthEdges': zero_length,
            'measuredProfile': measures}


def inspect_mesh(path):
    xy = []
    cells = []
    counts = {}
    wall_edges = set()
    with path.open(encoding='utf-8-sig') as stream:
        for line in stream:
            key, sep, value = line.partition('%')[0].strip().partition('=')
            if not sep:
                continue
            key, value = key.strip(), value.strip().split()[0]
            if key == 'NDIME' and value != '2':
                raise ValueError('Expected a 2D mesh')
            if key == 'NPOIN':
                xy = [tuple(map(float, next(stream).split()[:2])) for _ in range(int(value))]
            elif key == 'NELEM':
                for _ in range(int(value)):
                    row = list(map(int,next(stream).split()))
                    size = {5:3,9:4}.get(row[0])
                    if not size:
                        raise ValueError(f'Unsupported 2D cell type {row[0]}')
                    counts[row[0]] = counts.get(row[0],0) + 1
                    cells.append(row[1:1+size])
            elif key == 'MARKER_TAG':
                n = int(next(stream).split('=')[1].split()[0])
                for _ in range(n):
                    edge = next(stream).split()
                    if value.lower() == 'airfoil' and edge[0] == '3':
                        wall_edges.add(tuple(sorted(map(int,edge[1:3]))))
    wall_ids = {i for edge in wall_edges for i in edge}
    if not wall_ids or not cells:
        raise ValueError('Expected the airfoil wall marker and 2D fluid cells')
    wall = sorted({xy[i] for i in wall_ids})
    xs = sorted({x for x,y in wall})
    x0,x1 = xs[0],xs[-1]
    chord = x1-x0
    ymin,ymax = min(y for x,y in wall),max(y for x,y in wall)
    probes = [(x0+u*chord,y) for y in (ymin-0.1*chord,ymax+0.1*chord)
              for u in (0.15,0.5,0.85)]
    # For each chord station find a point strictly inside the closed wall polygon.
    interior = []
    for u in (0.15,0.5,0.85):
        x = x0+u*chord
        intersections = []
        for i,j in wall_edges:
            (xa,ya),(xb,yb) = xy[i],xy[j]
            if min(xa,xb) <= x < max(xa,xb):
                intersections.append(ya+(yb-ya)*(x-xa)/(xb-xa))
        if len(intersections) == 2:
            interior.append((x,sum(intersections)/2))
    probe_count = len(probes)
    probes.extend(interior)
    covered = [False]*len(probes)
    heights = []
    signs = [0,0,0]
    for ids in cells:
        vertices = [xy[i] for i in ids]
        a = cell_area(vertices)
        signs[0 if a>0 else 1 if a<0 else 2] += 1
        for i,j in zip(ids,ids[1:]+ids[:1]):
            if tuple(sorted((i,j))) not in wall_edges:
                continue
            xa,ya = xy[i]
            xb,yb = xy[j]
            length = math.hypot(xb-xa,yb-ya)
            if length:
                xc = sum(x for x,y in vertices)/len(vertices)
                yc = sum(y for x,y in vertices)/len(vertices)
                heights.append(abs((xb-xa)*(yc-ya)-(yb-ya)*(xc-xa))/length)
        if all(covered):
            continue
        left,right = min(x for x,y in vertices),max(x for x,y in vertices)
        for i,(x,y) in enumerate(probes):
            if not covered[i] and left <= x <= right:
                covered[i] = contains(vertices,x,y)
    hits = [{'x':x,'y':y,'containsFluid':hit} for (x,y),hit in zip(probes,covered)]
    return dict(domainXRange=[min(x for x,y in xy),max(x for x,y in xy)],
                domainYRange=[min(y for x,y in xy),max(y for x,y in xy)],
                firstCellWallNormalDistance=({'min':min(heights),'median':statistics.median(heights),'max':max(heights)}
                                             if heights else None),
                points=len(xy), wallPoints=len(wall), cellCounts=counts, areaSigns=signs,
                wallSha256=hashlib.sha256(repr(wall).encode()).hexdigest(),
                chordMaxGap=max(b-a for a,b in zip(xs,xs[1:])),
                wallXRange=[x0,x1], wallYRange=[ymin,ymax],
                probes=hits[:probe_count], interiorChecks=hits[probe_count:])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile', action='store_true', help='Inspect an ordered x y perimeter before meshing')
    parser.add_argument('path', type=Path)
    args = parser.parse_args()
    if not args.path.is_file():
        coords = args.path.with_name(args.path.stem + '_coords.txt')
        if not args.profile and coords.is_file():
            print(json.dumps({'missingMesh': str(args.path), 'coordinates': str(coords),
                              'profile': inspect_section(coords)}, indent=2))
        parser.exit(2, f'Missing {args.path}. Check the mesher log and run --profile on the ordered surface coordinates.\n')
    report = inspect_section(args.path) if args.profile else inspect_mesh(args.path)
    print(json.dumps(report, indent=2))
    if args.profile and not report['valid']:
        raise SystemExit(1)
