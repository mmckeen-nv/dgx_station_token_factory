"""Normalize source building-part occupancy, without inventing building designs.

OSM height is ground-to-roof; min_height is the bottom offset. Preserve that
source convention rather than adding the offsets twice. The output partitions
plan area and merges occupied vertical intervals. The RF mesher must use the
external union envelope, not the internal faces of these representation cells.
"""
from __future__ import annotations
import collections
import hashlib
import json
from pathlib import Path
from pyproj import CRS, Transformer
from shapely import make_valid
from shapely.geometry import Polygon, shape
from shapely.ops import transform, unary_union

REVISION = 'source-vertical-occupancy-v2'
MATERIAL_MAP = {'glass':'glass','concrete':'concrete','brick':'brick','wood':'wood',
                'metal':'metal','steel':'metal','aluminium':'metal','aluminum':'metal',
                'stone':'concrete','plaster':'plasterboard'}

def polygons(geometry):
    if geometry.is_empty:
        return []
    if isinstance(geometry, Polygon):
        return [geometry]
    return [p for item in getattr(geometry, 'geoms', []) for p in polygons(item)]

def finite_height(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and 0 < value < 1000

def is_osm(properties):
    return any(s.get('dataset') == 'OpenStreetMap' or s.get('provider') == 'osm'
               for s in properties.get('sources', []))

def interval(properties, parent=None):
    """Return normalized bottom/top above ground and explicit input provenance."""
    parent = parent or {}
    bottom = properties.get('min_height') or 0
    if not isinstance(bottom, (int, float)) or not 0 <= bottom < 1000:
        raise ValueError('Invalid source min_height')
    if finite_height(properties.get('height')):
        height, evidence = float(properties['height']), 'source'
        # OSM supplies top height. Other Overture providers follow its documented
        # height extent. Retain which convention was applied in each cell.
        top = height if is_osm(properties) else bottom + height
        semantics = 'OSM ground-to-roof height' if is_osm(properties) else 'Overture lowest-to-highest extent'
    elif finite_height(parent.get('height')):
        top, evidence = float(parent['height']), 'parent_source'
        semantics = 'Parent roof bound used for missing child height'
    else:
        floors = properties.get('num_floors') or parent.get('num_floors')
        top, evidence = (float(floors)*3.2, 'inferred_3.2m_per_floor') if finite_height(floors) else (12., 'assumed_12m_unknown')
        semantics = 'Explicit inferred roof height; not measured'
    if top <= bottom:
        raise ValueError(f'Source roof {top} is not above bottom {bottom}')
    return float(bottom), float(top), evidence, semantics

def partition_plan(items):
    """Disjoint polygon cells, each carrying all part records occupying its XY."""
    cells = []
    for item in items:
        remaining = item['geometry']
        next_cells = []
        for geom, active in cells:
            overlap = make_valid(geom.intersection(item['geometry']))
            if overlap.area <= 1e-8:
                next_cells.append((geom, active))
                continue
            difference = make_valid(geom.difference(item['geometry']))
            next_cells.extend((p, active) for p in polygons(difference) if p.area > 1e-8)
            next_cells.extend((p, active + [item]) for p in polygons(overlap) if p.area > 1e-8)
            remaining = make_valid(remaining.difference(geom))
        next_cells.extend((p, [item]) for p in polygons(remaining) if p.area > 1e-8)
        cells = next_cells
    return cells

def occupied_intervals(active):
    """Union touching/overlapping solids; retain genuine vertical air gaps."""
    merged = []
    for item in sorted(active, key=lambda x:(x['bottom'], x['top'], x['id'])):
        if merged and item['bottom'] <= merged[-1][1] + 1e-7:
            merged[-1][1] = max(merged[-1][1], item['top'])
            merged[-1][2].append(item)
        else:
            merged.append([item['bottom'], item['top'], [item]])
    return merged

def ground_height(city, x, y):
    t = city['terrain']; x0,y0,x1,y1 = t['bounds']; nx,ny = t['nx'],t['ny']
    if not x0 <= x <= x1 or not y0 <= y <= y1:
        raise ValueError('Building foundation exceeds the exact terrain mesh')
    u=(x-x0)/(x1-x0)*(nx-1);v=(y-y0)/(y1-y0)*(ny-1)
    i=min(nx-2,int(u));j=min(ny-2,int(v));fx=u-i;fy=v-j;h=t['heights_m']
    if fy <= fx:
        return (1-fx)*h[j][i]+(fx-fy)*h[j][i+1]+fy*h[j+1][i+1]
    return (1-fy)*h[j][i]+fx*h[j+1][i+1]+(fy-fx)*h[j+1][i]

def rebuild(city, raw_directory):
    raw_directory = Path(raw_directory)
    sources=json.loads((raw_directory/'building.geojson').read_text())['features']
    parts=json.loads((raw_directory/'building_part.geojson').read_text())['features']
    by_parent=collections.defaultdict(list)
    for child in parts:
        by_parent[child['properties']['building_id']].append(child)
    projection=Transformer.from_crs(4326, CRS.from_proj4(city['proj']), always_xy=True)
    output=[];warnings=[];stats=collections.Counter();materials=collections.Counter()
    for source in sorted(sources,key=lambda x:x['id']):
        parent=source['properties'];parent_id=source['id']
        if parent.get('is_underground'):
            continue
        footprint=make_valid(transform(projection.transform,shape(source['geometry'])))
        center=footprint.representative_point();foundation=ground_height(city,center.x,center.y)
        items=[]
        for feature in sorted(by_parent.get(parent_id,[]),key=lambda x:x['id']):
            p=feature['properties']
            if p.get('is_underground'):
                continue
            geometry=make_valid(transform(projection.transform,shape(feature['geometry']))).intersection(footprint)
            if geometry.area < .01:
                continue
            try:
                bottom,top,evidence,semantics=interval(p,parent)
            except ValueError as error:
                warnings.append({'feature':feature['id'],'reason':str(error),'handling':'Excluded invalid part; parent envelope fills uncovered plan area'})
                continue
            items.append(dict(id=feature['id'],geometry=geometry,bottom=bottom,top=top,evidence=evidence,semantics=semantics,properties=p))
        covered=unary_union([i['geometry'] for i in items]) if items else Polygon()
        remainder=make_valid(footprint.difference(covered))
        if remainder.area > .01:
            bottom,top,evidence,semantics=interval(parent)
            items.append(dict(id=parent_id,geometry=remainder,bottom=bottom,top=top,evidence=evidence,semantics=semantics,properties=parent))
        groups=collections.defaultdict(list);group_records=collections.defaultdict(dict)
        for geometry,active in partition_plan(items):
            for bottom,top,records in occupied_intervals(active):
                # One representative homogeneous facade family per merged solid.
                # Source labels do not establish the composition of wall layers.
                dominant=max(records,key=lambda x:(x['top'],x['id']))
                material=dominant['properties'].get('facade_material') or parent.get('facade_material')
                material_id=MATERIAL_MAP.get(material,'concrete')
                key=(bottom,top,material_id,dominant['evidence'])
                groups[key].append(geometry)
                for record in records:
                    group_records[key][record['id']]=record
        for group_index,(key,pieces) in enumerate(sorted(groups.items())):
            bottom,top,material_id,evidence=key
            records=list(group_records[key].values());dominant=max(records,key=lambda x:(x['top'],x['id']))
            material=dominant['properties'].get('facade_material') or parent.get('facade_material')
            for component,poly in enumerate(polygons(make_valid(unary_union(pieces)))):
                if poly.area < .01:
                    continue
                material_source='source_family_mapping' if material in MATERIAL_MAP else 'assumed_concrete_unknown'
                output.append(dict(id=f'{parent_id}-volume-{group_index}-{component}',parent_id=parent_id,
                    footprint=[[float(x),float(y)] for x,y in poly.exterior.coords],
                    holes=[[[float(x),float(y)] for x,y in ring.coords] for ring in poly.interiors],
                    height_m=round(top-bottom,6),base_z_m=round(foundation+bottom,6),ground_z_m=round(foundation,6),
                    bottom_above_ground_m=bottom,roof_above_ground_m=top,height_source=evidence,
                    material_id=material_id,material_source=material_source,source_material=material,
                    name=(parent.get('names') or {}).get('primary','Building'),
                    source=[s for item in records for s in item['properties'].get('sources',[])],
                    source_parts=[dict(id=item['id'],height=item['properties'].get('height'),min_height=item['properties'].get('min_height'),normalized_interval_m=[item['bottom'],item['top']],semantics=item['semantics']) for item in records],
                    geometry_note='Union of source vertical occupancy; raised gaps retained. Planar roofs and uniform facade slabs; interiors and shaped roofs not reconstructed.',
                    vertical_geometry_revision=REVISION))
                stats[evidence]+=1;materials[material_source]+=1
    if len(output)>5000:
        raise ValueError('Corrected source exceeds bounded CPU scene capacity')
    city['buildings']=output
    city['geometry_revision']=REVISION
    city['quality'].update(building_cells=len(output),height_sources=dict(stats),material_sources=dict(materials),vertical_source_warnings=warnings)
    city['assumptions']=[x for x in city['assumptions'] if not x.startswith('Building parts resolved')]
    city['assumptions'].append('Building parts use source vertical occupancy unions with OSM ground-to-roof semantics; raised gaps retained, interiors and shaped roofs absent. One flat foundation per parent at exact terrain-mesh height.')
    city['assumptions'].append('Facade materials remain representative homogeneous slab assumptions, including surfaces derived from merged building parts.')
    return city

def main():
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,required=True)
    parser.add_argument('--raw',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();city=rebuild(json.loads(args.source.read_text()),args.raw)
    raw=json.dumps(city,separators=(',',':'),ensure_ascii=False).encode();args.output.write_bytes(raw)
    print(json.dumps(dict(city=city['id'],cells=len(city['buildings']),sha256=hashlib.sha256(raw).hexdigest(),warnings=len(city['quality']['vertical_source_warnings']))))

if __name__=='__main__':
    main()
