"""Metric city scenes from real, pinned Overture extracts and a public terrain DEM."""
import collections,hashlib,json,math,sys
from pathlib import Path
from pyproj import CRS,Transformer
from shapely.geometry import shape,Polygon,MultiPolygon,box
from shapely.ops import transform,unary_union
from shapely import make_valid
import terrain
from vertical_geometry import rebuild as rebuild_vertical_occupancy
ROOT=Path(__file__).resolve().parent;OUT=ROOT.parent/'data';OUT.mkdir(exist_ok=True)
MATERIAL_MAP={'glass':'glass','concrete':'concrete','brick':'brick','wood':'wood','metal':'metal','steel':'metal','aluminium':'metal','aluminum':'metal','stone':'concrete','plaster':'plasterboard'}
# These are declared representative homogeneous layer assumptions, not surveyed walls.
MATERIALS=[{'id':k,'itu_type':k,'thickness_m':.04 if k=='glass' else .2,'provenance':'assumed','source':'ITU-R P.2040 material family; homogeneous thickness assumption, not surveyed facade'} for k in sorted(set(MATERIAL_MAP.values()))]
MATERIALS.append({'id':'ground','itu_type':'asphalt_concrete','thickness_m':.2,'provenance':'assumed','source':'Homogeneous ground surface assumption; actual asphalt/soil/vegetation not surveyed'})
ATTR=['© OpenStreetMap contributors, Overture Maps Foundation — ODbL 1.0','Overture building-height inputs include USGS 3DEP and other named feature sources; per-feature provenance retained','Terrain: Mapzen/Terrain Tiles, AWS Open Data; underlying USGS/GMTED/SRTM and other source attributions in SOURCES.md']

def polys(g):
 if g.is_empty:return []
 if isinstance(g,Polygon):return [g]
 if hasattr(g,'geoms'):return [p for x in g.geoms for p in polys(x)]
 return []

def write_city(meta):
 key=meta['id'];origin=meta['origin'];lon,lat=origin['lon'],origin['lat']
 proj=CRS.from_proj4(f'+proj=aeqd +lat_0={lat} +lon_0={lon} +datum=WGS84 +units=m +no_defs');forward=Transformer.from_crs(4326,proj,always_xy=True);back=Transformer.from_crs(proj,4326,always_xy=True)
 base_elev=terrain.elevation(lon,lat)
 def ground(x,y):
  lo,la=back.transform(x,y);return terrain.elevation(lo,la)-base_elev
 source=json.loads((ROOT/'raw'/key/'building.geojson').read_text())['features'];parts=json.loads((ROOT/'raw'/key/'building_part.geojson').read_text())['features']
 # Exact source occupancy is constructed only after the terrain mesh exists.
 buildings=[];stats=collections.Counter();material_counts=collections.Counter()
 roads=[]
 for f in json.loads((ROOT/'raw'/key/'segment.geojson').read_text())['features']:
  if f['properties'].get('subtype')!='road':continue
  g=transform(forward.transform,shape(f['geometry'])).intersection(box(-650,-650,650,650));segments=[g] if g.geom_type=='LineString' else list(g.geoms) if g.geom_type=='MultiLineString' else []
  for line in segments:
   coords=[]
   for x,y,*_ in line.coords:
    coords.append([round(x,4),round(y,4),round(ground(x,y)+.15,4)])
   roads.append({'id':f.get('id'),'points_m':coords,'class':f['properties'].get('class'),'source':'Overture transportation'})
 n=49;extent=650;terrain_grid=[]
 for iy in range(n):
  y=-extent+2*extent*iy/(n-1);terrain_grid.append([round(ground(-extent+2*extent*ix/(n-1),y),4) for ix in range(n)])
 result={'schema_version':1,'id':key,'name':meta['name'],'origin':{**origin,'elevation_reference_m':round(base_elev,4)},'crs':'local_aeqd','proj':proj.to_proj4(),'units':'m','axis_order':'x east, y north, z up; z relative to terrain height at origin','bounds':[-500,-500,500,500],'scene_extent_m':[-650,-650,650,650],'buildings':buildings,'roads':roads,'materials':MATERIALS,'terrain':{'material_id':'ground','bounds':[-extent,-extent,extent,extent],'nx':n,'ny':n,'heights_m':terrain_grid,'source':'Mapzen Terrain Tiles / AWS','resolution_note':'49x49 resampled mesh; underlying terrain resolution/age vary; no survey-grade accuracy claimed','interpolation':'bilinear'},'quality':{'building_cells':len(buildings),'parent_buildings':len(source),'downloaded_parts':len(parts),'height_sources':dict(stats),'material_sources':dict(material_counts),'measured_material_properties':False,'unknown_height_assumption_m':12,'inferred_storey_height_m':3.2},'data_release':'Overture 2026-11-18.0','attribution':ATTR,'assumptions':['LOD1 prismatic buildings, not detailed interiors or facade-layer surveys','Missing heights remain explicit 12m assumptions; floor counts use an explicit 3.2m/storey inference','Mapped facade labels select representative ITU material families; unknown facades default to assumed concrete','Building parts resolved to a non-overlapping highest-roof plan envelope; raised structures/interiors not fully reconstructed','Terrain is a dated public DEM sampled to a bounded mesh, not current surveying']}
 # Resolve source vertical intervals before publishing. Earlier plan-only clipping
 # could double-count min_height and discard lower stacked parts.
 result=rebuild_vertical_occupancy(result,ROOT/'raw'/key)
 raw=json.dumps(result,separators=(',',':'),ensure_ascii=False).encode();(OUT/(key+'.json')).write_bytes(raw)
 return {'id':key,'name':meta['name'],'url':key+'.json','sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'quality':result['quality']}
if __name__=='__main__':
 selection=json.loads((ROOT/'selection.json').read_text());manifest=[]
 for meta in selection['cities']:
  r=write_city(meta);manifest.append(r);print(json.dumps(r),flush=True);terrain.receipt()
 (OUT/'cities.json').write_text(json.dumps({'schema_version':1,'selection_seed':selection['seed'],'cities':manifest},indent=2))
