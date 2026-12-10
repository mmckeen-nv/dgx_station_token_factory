"""Build a scratch floor candidate from the operating plant and Hermes's placement decisions."""
import argparse
from copy import deepcopy
import json
import math
from pathlib import Path
import sys
import urllib.request

from engine import validate_plan
from quote_plan import operating_geometry, quote
from route_tiles import connect_selected_ports

PLACEMENT_KEYS=frozenset(('id','shop','name','rect','buffer','kind','clearance','ports','hall',
                          'parallel_to','recipes','edges','staff_counts','workforce','finance_actions',
                          'resize','hall_bounds'))


def validate_decision_keys(decision):
    """Reject ignored worker intent before producing or mutating a proposal."""
    def check(value,allowed,label):
        if not isinstance(value,dict):raise ValueError(label+' must be a JSON object')
        extra=set(value)-allowed
        if extra:
            raise ValueError('Unsupported '+label+' key(s): '+', '.join(sorted(map(str,extra)))+
                '. Allowed keys: '+', '.join(sorted(allowed))+
                '. Plan-level policy changes belong in your scratch plan JSON, not a placement specification; validate, quote and run a matched forecast before commissioning.')
    check(decision,PLACEMENT_KEYS,'placement specification')
    if 'resize' in decision:
        if not isinstance(decision['resize'],dict):raise ValueError('resize must map station IDs to JSON objects')
        for key,value in decision['resize'].items():check(value,{'rect','buffer','ports'},'resize.'+str(key))
    if isinstance(decision.get('hall'),dict):check(decision['hall'],{'id','name','rect'},'new hall')


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def get_snapshot(path):
    if path:
        return read_json(path)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open("http://__DGX_LOOPBACK__:8765/api/factory-live", timeout=10) as response:
        return json.load(response)


def dimensions(rect):
    x,y,w,h = rect
    if any(type(v) is not int for v in rect) or min(x,y)<0 or min(w,h)<1:
        raise ValueError("Footprints require integer x y w h and positive dimensions")
    return dict(x=x,y=y,w=w,h=h)


def select_port(tile, floor, occupied):
    x,y,w,h=(tile[k] for k in ("x","y","w","h"))
    candidates = ([(px,y-1) for px in range(x,x+w)] + [(px,y+h) for px in range(x,x+w)]
                  + [(x-1,py) for py in range(y,y+h)] + [(x+w,py) for py in range(y,y+h)])
    aisles=set(map(tuple,floor["aisles"]))
    best=None
    for px,py in candidates:
        if not (0<=px<floor["width"] and 0<=py<floor["height"]) or (px,py) in occupied:
            continue
        cost=min((abs(px-ax)+abs(py-ay) for ax,ay in aisles),default=10**9)
        if best is None or cost<best[0]:
            best=(cost,[px,py])
    if not best:
        raise ValueError("No unobstructed perimeter port available on "+tile["id"])
    return [best[1]]


def place(source, decision):
    validate_decision_keys(decision)
    p=deepcopy(source)
    f,g=p["floor"],p["network"]
    nodes={n["id"]:n for n in g["nodes"]}
    affected=[]
    key=decision.get("id")
    if key is None and not any(decision.get(k) for k in ("resize","staff_counts","workforce")):
        raise ValueError("Choose a new station id, existing stations to resize, or a staffing change")
    if key is None and any(k in decision for k in ("rect","shop","hall","parallel_to","buffer","recipes","edges")):
        raise ValueError("For existing stations put rect and buffer inside resize; use hall_bounds for existing halls")
    if key is not None:
        key,shop=decision["id"],decision["shop"]
        for label in (key,shop):
            if not isinstance(label,str) or not label.strip():
                raise ValueError("Station id and shop must have non-empty names")
        if key in nodes:
            raise ValueError("Station id already exists: "+key)
        if shop!="research_development" and decision.get("kind","station")=="station" and not decision.get("recipes") and not decision.get("parallel_to"):
            raise ValueError("Supply worker-authored recipes and material edges for a production station")
        tile=dict(id=key,**dimensions(decision["rect"]),type=decision.get("kind","station"),
                  rotation=0,clearance=decision.get("clearance",1),ports=decision.get("ports",[]))
        if type(decision["buffer"]) is not int or decision["buffer"]<1:
            raise ValueError("Specify a positive integer buffer")
        g["nodes"].append(dict(id=key,shop=shop,name=decision.get("name",key),kind=tile["type"],buffer=decision["buffer"]))
        f["tiles"].append(tile)
        affected.append(tile)
        reference=decision.get("parallel_to")
        if reference:
            if reference not in nodes or nodes[reference]["shop"]!=shop:
                raise ValueError("parallel_to must identify an existing station in the same shop")
            if reference in ("recv_raw","outbound") or decision.get("recipes") or decision.get("edges"):
                raise ValueError("Parallel cloning is for production recipes and their existing flows")
            copies=[dict(r,node=key,id=key+"__"+r["id"]) for r in g["recipes"] if r["node"]==reference]
            if not copies:
                raise ValueError("Selected station has no production recipes")
            g["recipes"].extend(copies)
            g["edges"].extend([dict(e,**{"from":key if e["from"]==reference else e["from"],
                                         "to":key if e["to"]==reference else e["to"]})
                               for e in g["edges"] if reference in (e["from"],e["to"])])
    for pool,count in decision.get("staff_counts",{}).items():
        if not p["resources"].get(pool,{}).get("human") or type(count) is not int or not 1<=count<=20000:
            raise ValueError("staff_counts requires an existing human resource pool and 1–20000 staffed crews")
        p["resources"][pool]["count"]=count
    by_id={t["id"]:t for t in f["tiles"]}
    for k,new in decision.get("resize",{}).items():
        if k not in nodes:raise ValueError("Unknown station to resize: "+k)
        if type(new.get("buffer",nodes[k]["buffer"])) is not int:raise ValueError("Buffer must be an integer")
        nodes[k]["buffer"]=new.get("buffer",nodes[k]["buffer"])
        if "rect" in new:
            t=by_id[k];prior_ports=t.get("ports",[]);t.update(dimensions(new["rect"]),rotation=0)
            x,y,w,h=(t[q] for q in ("x","y","w","h"))
            legal_ports=[c for c in prior_ports if ((c[1] in (y-1,y+h) and x<=c[0]<x+w) or (c[0] in (x-1,x+w) and y<=c[1]<y+h))]
            t["ports"]=new.get("ports",legal_ports)
            affected.append(t)
        elif "ports" in new:
            # Explicit access changes are valid without changing the footprint.
            # The shared router/validator still rejects interior or blocked ports.
            t=by_id[k];t["ports"]=deepcopy(new["ports"]);affected.append(t)
    buildings=f.setdefault("buildings",[])
    for hall_id,rect in decision.get("hall_bounds",{}).items():
        hall=next((b for b in buildings if b["id"]==hall_id),None)
        if not hall:raise ValueError("Unknown hall "+hall_id)
        hall.update(dimensions(rect))
    hall=decision.get("hall")
    if isinstance(hall,dict):
        if any(b["id"]==hall["id"] for b in buildings):raise ValueError("New hall ID already in use")
        buildings.append(dict(id=hall["id"],name=hall["name"],**dimensions(hall["rect"]),stations=[key]))
    elif hall:
        match=next((b for b in buildings if b["id"]==hall),None)
        if not match:raise ValueError("Unknown hall "+str(hall))
        match["stations"].append(key)
    if "workforce" in decision:
        if not isinstance(decision["workforce"], dict):
            raise ValueError("workforce must be an object with staffing settings")
        staffing = p.setdefault("workforce", {})
        for key, settings in decision["workforce"].items():
            if key == "pool_relief" and isinstance(settings, dict):
                staffing.setdefault(key, {}).update(settings)
            else:
                staffing[key] = settings
    if "finance_actions" in decision:
        p["finance_actions"]=decision["finance_actions"]
    if decision.get("recipes"):
        if any(r.get("node")!=key for r in decision["recipes"]):raise ValueError("Recipes must belong to the new station")
        g["recipes"].extend(decision["recipes"])
    g["edges"].extend(decision.get("edges",[]))
    occupied=set()
    for t in f["tiles"]:
        x,y,w,h=(t[k] for k in ("x","y","w","h"))
        if t.get("rotation") in (90,270):w,h=h,w
        if not (0<=x<x+w<=f["width"] and 0<=y<y+h<=f["height"]):raise ValueError("Off-site footprint: "+t["id"])
        occupied.update((a,b) for a in range(x,x+w) for b in range(y,y+h))
    f["aisles"]=[c for c in f["aisles"] if tuple(c) not in occupied]
    for t in affected:
        if not t["ports"]:t["ports"]=select_port(t,f,occupied)
    # Deleting covered aisle cells can sever existing access. Reconnect declared
    # ports, preserving every previously legal transport path where possible.
    connect_selected_ports(p,[t["id"] for t in f["tiles"]])
    return validate_plan(p)


def fit_capacity(snapshot, source, requests):
    """Fit worker-selected capacities using the same basis as capital validation."""
    import station_capital
    plan=deepcopy(source); changes={}
    for key,raw in requests:
        count=int(raw)
        if count<1 or key in changes:raise ValueError('Each station needs one positive capacity target')
        floor=plan['floor'];tile=next((t for t in floor['tiles'] if t['id']==key),None)
        if tile is None:raise ValueError('Unknown station: '+key)
        node=next(n for n in plan['network']['nodes'] if n['id']==key)
        asset=station_capital._assets(plan)[key]
        included,area=station_capital._basis(key,asset,snapshot.get('storage_anchor',{}))
        density=station_capital.catalog()[asset['shop']]['m2_per_extra_unit']
        basis=max(area+max(0,count-included)*density,asset['area_m2']+max(0,count-node['buffer'])*density)
        ow,oh=tile['w'],tile['h']
        if tile.get('rotation',0) in (90,270):ow,oh=oh,ow
        scale=floor['tile_m']**2
        hall=next((b for b in floor.get('buildings',[]) if key in b['stations']),None)
        shapes=[]
        for w in range(ow,ow+65):
            h=max(oh,math.ceil(basis/(w*scale)))
            if h<=oh+64:shapes.append((w,h))
        shapes.sort(key=lambda wh:(wh[0]*wh[1],sum(wh)))
        failure='No valid non-overlapping expansion';found=False
        for w,h in shapes:
            # Existing bays and occupied paths remain anchored. The complete
            # validator/forecast still checks ports, routes, WIP and finance.
            for x,y in sorted({(tile['x'],tile['y']),(tile['x']+ow-w,tile['y']),
                               (tile['x'],tile['y']+oh-h),(tile['x']+ow-w,tile['y']+oh-h)}):
                c=tile.get('clearance',0)
                if x<c or y<c or x+w+c>floor['width'] or y+h+c>floor['height']:continue
                spec={'resize':{key:{'rect':[x,y,w,h],'buffer':count}}}
                if hall:
                    hx,hy=min(x,hall['x']),min(y,hall['y'])
                    spec['hall_bounds']={hall['id']:[hx,hy,max(x+w,hall['x']+hall['w'])-hx,max(y+h,hall['y']+hall['h'])-hy]}
                try:
                    trial=place(plan,spec)
                    station_capital.validate_storage(plan,trial,snapshot.get('storage_anchor',{}))
                except (ValueError,KeyError) as exc:
                    failure=str(exc);continue
                plan=trial;changes[key]=spec['resize'][key];found=True;break
            if found:break
        if not found:raise ValueError(f'No anchored fit for {key}. Last geometry issue: {failure}. Use your own explicit resize coordinates.')
    return plan,changes



def site_parallel(snapshot, plan, spec, extra_crew):
    """Size and site a duplicate of the worker-selected workcell for a scratch quote."""
    validate_decision_keys(spec)
    floor, graph = plan["floor"], plan["network"]
    stations = {n["id"]: n for n in graph["nodes"]}
    reference = spec["parallel_to"]
    if reference not in stations or not spec.get("id") or spec["id"] in stations:
        raise ValueError("Choose an existing production station and a unique --id for the new cell")
    recipes = [r for r in graph["recipes"] if r["node"] == reference]
    if not recipes:
        raise ValueError("This station has no operating recipes")
    original = stations[reference]
    spec.setdefault("shop", original["shop"])
    price = snapshot["stationPrices"][spec["shop"]]
    spec.setdefault("buffer", min(original["buffer"], snapshot["physicalBufferLimits"].get(reference, original["buffer"])))
    if extra_crew:
        crews = {}
        for r in recipes:
            for pool, count in r["resources"].items():
                if plan["resources"][pool].get("human"):
                    crews[pool] = max(crews.get(pool, 0), count)
        spec["staff_counts"] = {pool: plan["resources"][pool]["count"] + n for pool, n in crews.items()}
    tiles = {t["id"]: t for t in floor["tiles"]}
    origin = tiles[reference]
    owning = next((b for b in floor.get("buildings", []) if reference in b["stations"]), None)
    if owning:
        spec.setdefault("hall", owning["id"])
    if "rect" in spec:
        return place(plan, spec)
    w = origin["w"]
    area = price["station_m2"] + max(0, spec["buffer"]-price["included_buffer"])*price["m2_per_extra_unit"]
    h = max(origin["h"], math.ceil(area/(w*floor["tile_m"]**2)))
    margin = spec.setdefault("clearance", origin.get("clearance", 1))
    # Prefer unused space inside the current hall, then allow a bounded hall extension.
    hall = next((b for b in floor.get("buildings", []) if b["id"] == spec.get("hall")), None)
    choices = []
    for y in range(max(margin, origin["y"]-64), min(floor["height"]-h-margin,origin["y"]+64)+1):
        for x in range(max(margin, origin["x"]-64), min(floor["width"]-w-margin,origin["x"]+64)+1):
            if any(x<=px<x+w and y<=py<y+h for px,py in floor["exits"]):
                continue
            blocked = False
            for t in tiles.values():
                ow,oh = t["w"],t["h"]
                if t.get("rotation",0) in (90,270):
                    ow,oh=oh,ow
                gap=max(margin,t.get("clearance",0))
                if x<t["x"]+ow+gap and t["x"]<x+w+gap and y<t["y"]+oh+gap and t["y"]<y+h+gap:
                    blocked=True
                    break
            if blocked:
                continue
            bx,by,bw,bh=x,y,w,h
            growth=0
            if hall:
                bx,by=min(x,hall["x"]),min(y,hall["y"])
                bw,bh=max(x+w,hall["x"]+hall["w"])-bx,max(y+h,hall["y"]+hall["h"])-by
                growth=bw*bh-hall["w"]*hall["h"]
            if any(b is not hall and bx<b["x"]+b["w"] and b["x"]<bx+bw and by<b["y"]+b["h"] and b["y"]<by+bh for b in floor.get("buildings",[])):
                continue
            choices.append((growth,abs(x-origin["x"])+abs(y-origin["y"]),x,y,[bx,by,bw,bh]))
    failure = "no vacant footprint"
    for _, _, x, y, bounds in sorted(choices)[:64]:
        spec["rect"]=[x,y,w,h]
        if hall:
            spec["hall_bounds"]={hall["id"]:bounds}
        try:
            return place(plan,spec)
        except ValueError as e:
            failure=str(e)
    raise ValueError("Automatic parallel placement failed: "+failure+". Use explicit geometry.")


def route_conveyor(source, spec):
    """Compile a worker-selected lane; never choose endpoints, cargo, or equipment."""
    from collections import deque
    import conveyors
    required={'id','from','to','items','class','speed_m_s','pitch_m'}
    if not isinstance(spec,dict) or set(spec)!=required:
        raise ValueError('Lane spec requires exactly id, from, to, items, class, speed_m_s, pitch_m')
    p=deepcopy(source); f=p['floor']; tiles={t['id']:t for t in f['tiles']}
    if spec['from']==spec['to'] or any(spec[k] not in tiles for k in ('from','to')):
        raise ValueError('Choose distinct existing source and destination stations')
    if any(b['id']==spec['id'] for b in p.get('conveyors',[])):
        raise ValueError('Choose a new lane id; existing lanes are preserved')
    edges={(e['from'],e['to'],e['item']) for e in p['network']['edges']}
    if not spec['items'] or any((spec['from'],spec['to'],item) not in edges for item in spec['items']):
        raise ValueError('Every selected material must have an existing source/destination edge')
    width,height=f['width'],f['height']; occupied=set()
    def bounds(t):
        w,h=t['w'],t['h']
        if t.get('rotation',0) in (90,270):w,h=h,w
        return t['x'],t['y'],w,h
    for t in tiles.values():
        x,y,w,h=bounds(t);occupied.update((a,b) for a in range(x,x+w) for b in range(y,y+h))
    belt_cells={tuple(c) for b in p.get('conveyors',[]) for c in b['cells']}
    blocked=occupied|belt_cells|set(map(tuple,f['exits']))
    def perimeter(t):
        x,y,w,h=bounds(t)
        cells=([(a,y-1) for a in range(x,x+w)]+[(a,y+h) for a in range(x,x+w)]+
               [(x-1,b) for b in range(y,y+h)]+[(x+w,b) for b in range(y,y+h)])
        return sorted(c for c in cells if 0<=c[0]<width and 0<=c[1]<height and c not in blocked)
    def search(starts,goals,obstacles):
        parents={c:None for c in starts};q=deque(starts)
        while q:
            c=q.popleft()
            if c in goals:
                path=[]
                while c is not None:path.append(c);c=parents[c]
                return list(reversed(path))
            x,y=c
            for n in ((x-1,y),(x+1,y),(x,y-1),(x,y+1)):
                if 0<=n[0]<width and 0<=n[1]<height and n not in obstacles and n not in parents:
                    parents[n]=c;q.append(n)
        raise ValueError('No nonoverlapping lane fits between the selected station perimeters; revise your placement or endpoints')
    cells=search(perimeter(tiles[spec['from']]),set(perimeter(tiles[spec['to']])),blocked)
    if len(cells)<2:raise ValueError('Selected terminals need distinct cells')
    aisles=set(map(tuple,f['aisles']))
    # Preserve connected exit access; service aisles may cross grade-separated belts.
    if not aisles.intersection(cells):aisles.update(search(cells,aisles,occupied))
    aisles.update(cells);f['aisles']=[list(c) for c in sorted(aisles)]
    for key,port in ((spec['from'],cells[0]),(spec['to'],cells[-1])):
        if list(port) not in tiles[key]['ports']:tiles[key]['ports'].append(list(port))
    p.setdefault('conveyors',[]).append(dict(spec,cells=[list(c) for c in cells]))
    conveyors.validate(p)
    return p


def main():
    cli=argparse.ArgumentParser(description=__doc__,epilog="For standalone expansion use resize and hall_bounds without a new station ID. For a parallel cell include parallel_to and choose its own id/shop/rect/buffer. staff_counts sets total operating crews per named pool; paid people per crew come from the shop staffing model. workforce.pool_relief sets extra paid people per shift by pool. Optional decision JSON keys: name, kind, clearance, ports, hall (id or {id,name,rect}), workforce, recipes, edges, finance_actions, resize ({id:{rect,buffer}}), hall_bounds ({id:[x,y,w,h]}). Fresh output only. A failed quote never produces a publishable candidate.")
    cli.add_argument("--conveyor-route",type=Path,help="Route and append YOUR selected lane spec (id, from, to, items, class, speed_m_s, pitch_m). Preserves existing belts; finds legal distinct terminals and obstacle-free orthogonal path; writes a quoted scratch plan only. Use --base to combine with your production expansion.")
    cli.add_argument("--conveyors",type=Path,help="Your JSON list of complete conveyor lane definitions; replaces lanes in the scratch plan. Quote and forecast before commissioning.")
    cli.add_argument("--aisle-priority-wait",type=int,metavar="SECONDS",help="Reserve a carrier and contested aisle once the oldest eligible transfer waits this long (15–3600 seconds). Can revise a scratch proposal via --base.")
    cli.add_argument("--parallel",metavar="EXISTING_STATION",help="Place and route a parallel production cell; choose its new --id. Defaults to the source station’s usable buffer capacity.")
    cli.add_argument("--add-crew",action="store_true",help="Hire the parallel station's full required crews; their wages and benefits recur every shift")
    cli.add_argument("--fit",nargs=2,action="append",metavar=("STATION","CAPACITY"),help="Find a valid nearby layout for a chosen buffer target. Repeat for several stations. Writes a quoted scratch proposal only.")
    cli.add_argument("--snapshot",type=Path,help="Saved live-state snapshot; defaults to the current VM feed")
    cli.add_argument("--base",type=Path,help="Start from your scratch candidate instead of the operating plan")
    cli.add_argument("--survey",action="store_true",help="Print coordinates, capacities and hall membership")
    cli.add_argument("--spec",type=Path,help="Your decision JSON; direct flags override supplied values")
    cli.add_argument("--id");cli.add_argument("--shop");cli.add_argument("--name")
    cli.add_argument("--rect",type=int,nargs=4,metavar=("X","Y","W","H"))
    cli.add_argument("--buffer",type=int);cli.add_argument("--hall",help="Existing hall ID")
    cli.add_argument("--workforce",type=Path,help="Worker's workforce JSON")
    cli.add_argument("--out",type=Path,help="Fresh scratch filename; never the published automotive-plan.json")
    args=cli.parse_args()
    state=get_snapshot(args.snapshot);source=read_json(args.base) if args.base else operating_geometry(state)
    if args.survey:
        print(json.dumps({"layout":state["layout"],"tile_m":source["floor"]["tile_m"],
                          "bounds":[source["floor"]["width"],source["floor"]["height"]],
                          "halls":source["floor"].get("buildings",[]),"tiles":source["floor"]["tiles"],
                          "physical_limits":state["physicalBufferLimits"],
                          "stock":{k:sum(v.values()) for k,v in state["stock"].items()},
                          "declared":{n["id"]:n["buffer"] for n in source["network"]["nodes"]}},indent=2));return
    if not args.out or args.out.exists() or args.out.name.lower()=="automotive-plan.json":
        cli.error("Use --out with a fresh scratch filename (never automotive-plan.json)")
    spec=read_json(args.spec) if args.spec else {}
    try:validate_decision_keys(spec)
    except ValueError as exc:cli.error(str(exc))
    for k in ("id","shop","name","rect","buffer","hall"):
        if getattr(args,k) is not None:spec[k]=getattr(args,k)
    if args.workforce:spec["workforce"]=read_json(args.workforce)
    for k in (("shop","rect","buffer") if "id" in spec and not args.parallel else ()):
        if k not in spec:cli.error("Choose --"+k+" or provide it in --spec")
    if args.add_crew and not args.parallel:cli.error("--add-crew requires --parallel")
    if args.parallel:spec["parallel_to"]=args.parallel
    if args.fit and spec:cli.error("Use either --fit or a manual placement specification")
    if args.aisle_priority_wait is not None:
        source=deepcopy(source)
        source["aisle_priority_wait_s"]=args.aisle_priority_wait
    if args.conveyor_route:
        if args.conveyors or args.fit or args.parallel or spec:cli.error("Use --conveyor-route with --base/--out, without other placement actions")
        source=route_conveyor(source,read_json(args.conveyor_route))
    if args.conveyors:
        source=deepcopy(source)
        source["conveyors"]=json.loads(args.conveyors.read_text(encoding="utf-8-sig"))
    if args.fit:
        result,changes=fit_capacity(state,source,args.fit)
        spec={"resize":changes}
    elif args.parallel:
        result=site_parallel(state,source,spec,args.add_crew)
    elif not spec and (args.aisle_priority_wait is not None or args.conveyors or args.conveyor_route):
        result=validate_plan(source)
    else:
        result=place(source,spec)
    try: review=quote(state,result)
    except (KeyError,ValueError,TypeError) as err:
        print("Geometry validated. Investment or operational checks rejected this proposal:",err,file=sys.stderr)
        print("Use --survey, then revise your --spec (resize, hall_bounds, workforce, finance_actions) or --base.",file=sys.stderr)
        raise SystemExit(2)
    with args.out.open("x",encoding="utf-8") as out:
        json.dump(result,out,separators=(",",":"))
    staffing = review["staffing"]
    weekly_payroll = sum(row["weekly_fte"] * 40 * row["hourly_cost"] for row in staffing["labor_rates"])
    print(json.dumps({"mode":"validated_scratch_only","path":str(args.out),"source_layout":state["layout"],
                      "station":spec.get("id"),"resized":list(spec.get("resize",{})),"staff_counts":spec.get("staff_counts",{}),"installation":review["installed_cost"],
                      "scheduled_people_now":staffing["on_duty"],"weekly_fte":staffing["weekly_fte"],
                      "projected_weekly_wages_and_benefits_usd":round(weekly_payroll, 2),
                      "cash_after_purchase":review["cash_after_purchase"]["cash"]},indent=2))


if __name__=="__main__":
    try:main()
    except (ValueError,KeyError,TypeError,OSError) as error:sys.exit(str(error))
