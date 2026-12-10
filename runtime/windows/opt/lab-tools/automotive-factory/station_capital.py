"""Installed cell capital and physical storage for the automotive demo (nominal USD)."""
from collections import defaultdict
import conveyors
from math import ceil, floor

# Each row: equipment, furnished buffer units, standard cell m²,
# additional m² per storage unit, and installed rack/fixture cost per unit.
# Scope and source comparables are documented in STATION-CAPITAL.md.
_RATES = {
    "receiving": (85_000, 100, 64, 0.25, 35),
    "blanking": (650_000, 32, 80, 0.50, 65),
    "stamping": (2_500_000, 24, 80, 1.0, 120),
    "body_weld": (300_000, 4, 80, 12, 850),
    "paint": (450_000, 4, 80, 15, 1_200),
    "trim": (65_000, 4, 64, 8, 420),
    "chassis": (175_000, 4, 80, 8, 650),
    "marriage": (250_000, 2, 80, 15, 900),
    "final_assembly": (95_000, 2, 64, 15, 650),
    "test": (225_000, 2, 64, 15, 900),
    "shipping": (75_000, 2, 64, 18, 300),
    "battery_inspection": (135_000, 32, 64, 0.5, 95),
    "battery_assembly": (165_000, 12, 64, 1, 180),
    "battery_test": (180_000, 8, 64, 1.5, 230),
    "research_development": (325_000, 4, 64, 2, 250),
    "storage": (40_000, 24, 32, 0.5, 55),
    "general_station": (100_000, 8, 48, 2, 150),
}
FLOOR_USD_PER_M2 = 325   # fit-out of additional space inside the existing campus


def catalog():
    return {shop: dict(installed_usd=v[0], included_buffer=v[1], station_m2=v[2],
                       m2_per_extra_unit=v[3], buffer_unit_usd=v[4],
                       floor_usd_per_extra_m2=FLOOR_USD_PER_M2)
            for shop, v in _RATES.items()}


def _family(node):
    shop = node.get("shop")
    if shop in _RATES:
        return shop
    return "storage" if node.get("kind") == "storage" else "general_station"


# A programmable cell is priced at least as highly as its most expensive
# manufacturing function. Renaming a press as a trim or storage bay gives no discount.
_STAGE_EQUIPMENT = {
    "blanking": "blanking", "stamping_body": "stamping", "stamping_closures": "stamping",
    "body_subassembly": "body_weld", "body_joining": "body_weld",
    "e_coat": "paint", "primer": "paint", "basecoat": "paint", "clearcoat": "paint",
    "paint_cure": "paint", "interior_trim": "trim", "chassis_assembly": "chassis",
    "powertrain_install": "chassis", "marriage": "marriage", "final_assembly": "final_assembly",
    "end_of_line_test": "test", "final_inspection": "test",
}


def _assets(plan):
    scale = plan["floor"]["tile_m"]
    tiles = {tile["id"]: tile for tile in plan["floor"]["tiles"]}
    equipment = defaultdict(set)
    for recipe in plan["network"]["recipes"]:
        family = _STAGE_EQUIPMENT.get(recipe.get("process_stage"))
        if family:
            equipment[recipe["node"]].add(family)
    assets = {}
    for node in plan["network"]["nodes"]:
        tile = tiles[node["id"]]
        family = max([_family(node), *sorted(equipment[node["id"]])], key=lambda k: _RATES[k][0])
        assets[node["id"]] = dict(shop=family, buffer=node["buffer"],
                                  area_m2=tile["w"] * tile["h"] * scale**2,
                                  position=(tile["x"], tile["y"], tile.get("rotation", 0)))
    return assets


def storage_anchor(plan):
    """Capture the immutable commissioning footprint/capacity of existing equipment."""
    return {key: {f: a[f] for f in ("shop", "buffer", "area_m2")}
            for key, a in _assets(plan).items()}


def _basis(key, asset, anchor):
    entry = anchor.get(key, {})
    if entry.get("shop") == asset["shop"]:
        return entry["buffer"], entry["area_m2"]
    _, included, area, _, _ = _RATES[asset["shop"]]
    return included, area


def storage_limits(plan, anchor):
    """Physical unit ceilings, including the specifically commissioned old bins."""
    limits = {}
    for key, asset in _assets(plan).items():
        included, area = _basis(key, asset, anchor)
        density = _RATES[asset["shop"]][3]
        limits[key] = max(0, included + floor((asset["area_m2"] - area) / density + 1e-9))
    return limits


def _check_overflow_routes(plan, key):
    graph = plan["network"]
    inbound, onward = defaultdict(set), defaultdict(set)
    materials = set()
    for edge in graph["edges"]:
        source, dest, item = edge["from"], edge["to"], edge["item"]
        inbound[item, dest].add(source)
        onward[item, source].add(dest)
        if key in (source, dest):
            materials.add(item)

    def reaches(paths, item, endpoints):
        visited = {key}
        stack = [key]
        while stack:
            for station in paths.get((item, stack.pop()), ()):
                if station in endpoints:
                    return True
                if station not in visited:
                    visited.add(station)
                    stack.append(station)
        return False

    if not materials:
        raise ValueError(f"{key}: overflow storage needs material routes")
    for item in materials:
        sources = {r["node"] for r in graph["recipes"] if item in r["output"]}
        sinks = {r["node"] for r in graph["recipes"] if item in r["input"]}
        if item in plan["raw_materials"]:
            sources.add("recv_raw")
        if item == "car_passed" or item.endswith(":passed"):
            sinks.add("outbound")
        if not reaches(inbound, item, sources - {key}) or not reaches(onward, item, sinks - {key}):
            raise ValueError(f"{key}: overflow storage needs {item} routes from supply to consumption")


def validate_storage(old_plan, new_plan, anchor=None):
    """Check after geometric/route validation, before accepting a floor revision."""
    if old_plan and new_plan["floor"]["tile_m"] != old_plan["floor"]["tile_m"]:
        raise ValueError("Keep the commissioned tile scale; allocate additional physical cells")
    if anchor is None:
        anchor = storage_anchor(old_plan) if old_plan else {}
    limits = storage_limits(new_plan, anchor)
    old = _assets(old_plan) if old_plan else {}
    assets = _assets(new_plan)
    store_ids = {n["id"] for n in new_plan["network"]["nodes"]
                 if n.get("kind") == "storage" or _family(n) == "storage"}
    for key, asset in assets.items():
        included, area = _basis(key, asset, anchor)
        unit_area = _RATES[asset["shop"]][3]
        # A machine keeps its base footprint even if the worker lowers its buffer.
        required = area + max(0, asset["buffer"] - included) * unit_area
        # The rollout can leave paid fixtures waiting on more floor. An unrelated
        # investment cannot activate them: engine admission still uses the physical limit.
        if asset["area_m2"] + 1e-8 < required and asset != old.get(key):
            raise ValueError(f"{key} needs {required:g} m² for {asset['buffer']} buffer units; "
                             f"footprint is {asset['area_m2']:g} m², physical limit {limits[key]}")
        previous = old.get(key)
        if previous and previous["shop"] == asset["shop"]:
            added = asset["buffer"] - previous["buffer"]
            if added > 0 and asset["area_m2"] - previous["area_m2"] + 1e-8 < added * unit_area:
                raise ValueError(f"{key}: expanding by {added} needs {added * unit_area:g} additional m²")
        if key in store_ids - {"recv_raw", "outbound"}:
            _check_overflow_routes(new_plan, key)
    return limits


def quote_layout(old_plan, new_plan):
    """One-time gross investment. Retired equipment produces no immediate proceeds."""
    old = _assets(old_plan) if old_plan else {}
    items = []
    for key, asset in _assets(new_plan).items():
        shop = asset["shop"]
        install, included, area, _, per_unit = _RATES[shop]
        previous = old.get(key)
        changes = []
        if not previous or previous["shop"] != shop:
            changes.append(("install", install))
            previous_buffer, previous_area = included, area
        else:
            previous_buffer, previous_area = previous["buffer"], previous["area_m2"]
            if asset["position"] != previous["position"]:
                changes.append(("relocate", ceil(install * 0.08)))
        changes.extend([
            ("buffer fixtures", max(0, asset["buffer"] - previous_buffer) * per_unit),
            ("floor fit-out", ceil(max(0, asset["area_m2"] - previous_area) * FLOOR_USD_PER_M2)),
        ])
        for reason, cost in changes:
            if cost:
                items.append(dict(node=key, shop=shop, reason=reason, cost_usd=cost))
    items.extend(conveyors.quote(old_plan,new_plan))
    return dict(total_usd=sum(row["cost_usd"] for row in items), items=items)


def installed_value(plan):
    return quote_layout(None, plan)["total_usd"]
