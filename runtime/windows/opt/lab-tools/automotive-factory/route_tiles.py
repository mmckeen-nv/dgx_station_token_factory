"""Route the material edges a worker designed on the worker's declared aisle grid."""
from argparse import ArgumentParser
from collections import deque
import json
from pathlib import Path

def route_tiles(plan):
    floor = plan["floor"]
    aisles = set(map(tuple, floor["aisles"]))
    ports = {t["id"]: set(map(tuple, t["ports"])) for t in floor["tiles"]}
    by_pair = {}
    routes = []
    for edge in plan["network"]["edges"]:
        a, b = edge["from"], edge["to"]
        if (a, b) not in by_pair:
            start, goals = ports[a] & aisles, ports[b] & aisles
            queue = deque(sorted(start))
            prev = {p: None for p in queue}
            while queue:
                here = queue.popleft()
                if here in goals:
                    break
                x, y = here
                for point in ((x-1,y),(x+1,y),(x,y-1),(x,y+1)):
                    if point in aisles and point not in prev:
                        prev[point] = here
                        queue.append(point)
            else:
                raise ValueError(f"No aisle path between {a} and {b}; edit the floor or ports")
            cells = []
            while here is not None:
                cells.append(here)
                here = prev[here]
            by_pair[a,b] = list(reversed(cells))
        routes.append({**edge, "cells": by_pair[a,b]})
    return routes

def connect_selected_ports(plan, station_ids):
    """Connect only designer-selected stations to the closest exit-connected aisle."""
    floor = plan["floor"]
    width, height = floor["width"], floor["height"]
    if not all(type(n) is int and 1 <= n <= 512 for n in (width, height)):
        raise ValueError("Floor dimensions must be 1..512")
    tiles = {tile["id"]: tile for tile in floor["tiles"]}
    if set(station_ids) - tiles.keys():
        raise ValueError("Unknown station in --connect-ports")
    aisles = set(map(tuple, floor["aisles"]))
    exits = set(map(tuple, floor["exits"]))
    if not exits or not exits <= aisles:
        raise ValueError("Existing exits must already touch floor aisles")
    occupied = set()
    for t in tiles.values():
        w, h = t["w"], t["h"]
        if t.get("rotation") in (90, 270):
            w,h = h,w
        if not (0 <= t["x"] < t["x"]+w <= width and 0 <= t["y"] < t["y"]+h <= height):
            raise ValueError(f"Invalid footprint at {t['id']}")
        occupied.update((x,y) for x in range(t["x"],t["x"]+w) for y in range(t["y"],t["y"]+h))
    if aisles & occupied:
        raise ValueError("An existing aisle crosses equipment. Review and correct it before adding ports.")

    def neighbors(point):
        x,y = point
        return ((x-1,y),(x+1,y),(x,y-1),(x,y+1))

    def connected():
        seen = {min(exits)}
        queue = deque(seen)
        while queue:
            for point in neighbors(queue.popleft()):
                if point in aisles and point not in seen:
                    seen.add(point)
                    queue.append(point)
        return seen

    before = len(aisles)
    reachable = connected()
    access_points = [(key, tuple(port)) for key in dict.fromkeys(station_ids) for port in tiles[key]["ports"]]
    for key, port in [*(("exit", cell) for cell in sorted(exits)), *access_points]:
        if port in reachable:
            continue
        if port in occupied or not (0 <= port[0] < width and 0 <= port[1] < height):
            raise ValueError(f"Invalid selected port {key} {port}")
        previous = {port: None}
        queue = deque([port])
        while queue:
            point = queue.popleft()
            if point in reachable:
                while point is not None:
                    aisles.add(point)
                    point = previous[point]
                break
            for near in neighbors(point):
                x,y = near
                if 0 <= x < width and 0 <= y < height and near not in occupied and near not in previous:
                    previous[near] = point
                    queue.append(near)
        else:
            raise ValueError(f"No unobstructed aisle path for {key} port {port}")
        reachable = connected()
    floor["aisles"] = sorted(aisles)
    # Keep legal paths verbatim. Only replace paths made invalid by a placement change.
    old = {(r["from"],r["to"],r["item"]): r for r in floor["routes"]}
    updated = []
    for alternative in route_tiles(plan):
        key = (alternative["from"],alternative["to"],alternative["item"])
        original = old.get(key)
        cells = [tuple(p) for p in original["cells"]] if original else []
        if (cells and cells[0] in set(map(tuple, tiles[key[0]]["ports"]))
                and cells[-1] in set(map(tuple, tiles[key[1]]["ports"]))
                and all(p in aisles for p in cells)
                and all(b in neighbors(a) for a,b in zip(cells,cells[1:]))):
            updated.append(original)
        else:
            updated.append(alternative)
    floor["routes"] = updated
    from layout_rules import validate
    validate(floor,plan["network"])
    return len(aisles)-before


def connect_recipe_ports(plan):
    """Connect unambiguous material producers and consumers in an authored BOM."""
    graph = plan["network"]
    sources, destinations = {}, {}
    for recipe in graph["recipes"]:
        for item, amount in recipe["output"].items():
            if amount > recipe["input"].get(item, 0):
                sources.setdefault(item, set()).add(recipe["node"])
        for item in recipe["input"]:
            destinations.setdefault(item, set()).add(recipe["node"])
    for item in plan["raw_materials"]:
        sources[item] = {"recv_raw"}
    for recipe in graph["recipes"]:
        if recipe.get("process_stage") == "final_inspection":
            for item in recipe["output"]:
                destinations.setdefault(item, set()).add("outbound")
    for item, sinks in sorted(destinations.items()):
        producers = sources.get(item, set())
        reached = set(producers)
        paths = [edge for edge in graph["edges"] if edge["item"] == item]
        while True:
            expanded = reached | {edge["to"] for edge in paths if edge["from"] in reached}
            if expanded == reached:
                break
            reached = expanded
        for sink in sorted(sinks - reached):
            if len(producers) != 1:
                raise ValueError(f"Choose a supplier for {item} -> {sink}; producers: {sorted(producers)}")
            graph["edges"].append({"from": next(iter(producers)), "to": sink, "item": item})


def route_road(start, end, blocked, width, height):
    """Find a rectilinear path between two designer-selected road endpoints."""
    from heapq import heappop, heappush
    start, end = tuple(start), tuple(end)
    if start in blocked or end in blocked:
        raise ValueError(f"Road endpoint lies inside a station: {start} or {end}")
    def distance(p):
        return abs(p[0]-end[0])+abs(p[1]-end[1])
    previous={start:None}; cost={start:0}; queue=[(distance(start),distance(start),start)]
    while queue:
        _,_,point=heappop(queue)
        if point==end:
            path=[]
            while point is not None:
                path.append(point);point=previous[point]
            return path[::-1]
        x,y=point
        for neighbor in ((x+1,y),(x-1,y),(x,y+1),(x,y-1)):
            u,v=neighbor;steps=cost[point]+1
            if not (0<=u<width and 0<=v<height) or neighbor in blocked or steps>=cost.get(neighbor,float('inf')):
                continue
            previous[neighbor]=point;cost[neighbor]=steps
            heappush(queue,(steps+distance(neighbor),distance(neighbor),neighbor))
    raise ValueError(f"No unobstructed road between {start} and {end}")


def apply_campus(plan, design):
    """Compile worker-drawn orthogonal road segments and absolute station placements."""
    floor = plan["floor"]
    width, height = design["width"], design["height"]
    if not all(type(v) is int and 1 <= v <= 512 for v in (width, height)):
        raise ValueError("Campus width and height must be 1..512 tiles")
    tiles = {t["id"]: t for t in floor["tiles"]}
    if set(design["placements"]) != set(tiles):
        raise ValueError("Specify one placement for each station ID on the current floor")
    for key, placement in design["placements"].items():
        for field in ("x", "y", "ports"):
            tiles[key][field] = placement[field]
        for field in ("w", "h", "rotation"):
            if field in placement:
                tiles[key][field] = placement[field]
    roads = set()
    mode=design.get("road_routing","straight")
    if mode not in ("straight","avoid_footprints"):
        raise ValueError("road_routing must be straight or avoid_footprints")
    blocked=set()
    for tile in tiles.values():
        w,h=tile["w"],tile["h"]
        if tile.get("rotation",0) in (90,270):
            w,h=h,w
        if not all(type(k) is int for k in (w,h,tile["x"],tile["y"])) or not (1<=w<=width and 1<=h<=height):
            raise ValueError("Invalid station footprint")
        blocked.update((i,j) for i in range(tile["x"],tile["x"]+w) for j in range(tile["y"],tile["y"]+h))
    for start, end in design["roads"]:
        x, y = start
        u, v = end
        if not all(type(c) is int for c in (x, y, u, v)):
            raise ValueError("Road endpoints must be integer tile coordinates")
        if not (0 <= x < width and 0 <= u < width and 0 <= y < height and 0 <= v < height):
            raise ValueError("Road endpoints outside campus")
        if mode=="avoid_footprints":
            roads.update(route_road(start,end,blocked,width,height))
            continue
        if x != u and y != v:
            raise ValueError("Roads must be horizontal or vertical")
        roads.update((xx, yy) for xx in range(min(x,u), max(x,u)+1)
                     for yy in range(min(y,v), max(y,v)+1))
    floor.update(width=width, height=height, exits=design["exits"], buildings=design["buildings"],
                 aisles=sorted(roads))
    floor["routes"] = route_tiles(plan)
    from layout_rules import validate
    validate(floor, plan["network"])


if __name__ == "__main__":
    par = ArgumentParser(description=__doc__)
    par.add_argument("candidate", type=Path)
    par.add_argument("output", type=Path)
    par.add_argument("--campus", type=Path, help="Worker design JSON: width, height, placements by station ID, roads as endpoint pairs, exits and buildings")
    par.add_argument("--from-recipes", action="store_true", help="Compile missing, single-producer transport links from the worker-authored BOM; choose ambiguous supply paths explicitly")
    par.add_argument("--connect-ports", action="append", metavar="STATION", help="Join your named station's declared ports to the nearest exit-connected aisle. Repeat for multiple stations; review output before publishing.")
    args = par.parse_args()
    if args.connect_ports and args.campus:
        par.error("Compile a campus first, then connect selected station ports as a separate operation")
    if args.candidate.resolve() == args.output.resolve():
        par.error("Use a separate output file and review the result before publishing")
    p = json.loads(args.candidate.read_text(encoding="utf-8-sig"))
    if args.from_recipes:
        connect_recipe_ports(p)
    if args.campus:
        apply_campus(p, json.loads(args.campus.read_text(encoding="utf-8-sig")))
    elif args.connect_ports:
        added = connect_selected_ports(p,args.connect_ports)
        print(f"Added {added} aisle cells for {len(set(args.connect_ports))} selected stations.")
    else:
        p["floor"]["routes"] = route_tiles(p)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(p, stream, separators=(",",":"))
    print(f"Routed {len(p['floor']['routes'])} declared edges. Validate the output with check.cmd.")
