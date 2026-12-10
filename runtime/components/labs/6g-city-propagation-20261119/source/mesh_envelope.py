"""External envelope of source occupied prisms, preserving gaps and facade materials.

This interprets supplied city occupancy; it does not infer or design buildings.
"""
import math
from collections import defaultdict
from shapely.geometry import Polygon,LineString
from shapely.geometry.polygon import orient
from shapely.ops import unary_union
import shapely

class Buffer:
 def __init__(self):self.vertices=[];self.faces=[];self.lookup={}
 def index(self,p):
  p=tuple(map(float,p))
  if p not in self.lookup:self.lookup[p]=len(self.vertices);self.vertices.append(p)
  return self.lookup[p]
 def wall(self,a,b,lo,hi):
  if math.dist(a,b)<1e-8 or hi-lo<1e-8:return
  aa=self.index((*a,lo));bb=self.index((*b,lo));cc=self.index((*b,hi));dd=self.index((*a,hi));self.faces.extend([(aa,bb,cc),(aa,cc,dd)])
 def cap(self,poly,z,up):
  for polygon in polygons(poly):
   for tri in shapely.constrained_delaunay_triangles(polygon).geoms:
    coords=list(orient(tri,sign=1).exterior.coords)[:3];face=tuple(self.index((*xy,z)) for xy in coords);self.faces.append(face if up else face[::-1])

def polygons(geometry):
 if geometry.is_empty:return []
 if geometry.geom_type=='Polygon':return [orient(geometry,sign=1)]
 if geometry.geom_type in ('MultiPolygon','GeometryCollection'):return [p for g in geometry.geoms for p in polygons(g)]
 return []

def lines(geometry):
 if geometry.is_empty:return []
 if geometry.geom_type=='LineString':return [geometry]
 if geometry.geom_type in ('MultiLineString','GeometryCollection'):return [p for g in geometry.geoms for p in lines(g)]
 return []

def envelope_meshes(buildings):
 """Return (parent_id, material_id, vertices, faces) external surface meshes.

 Each building tuple is (source record, footprint polygon, bottom z, thickness).
 The input may have adjacent XY cells and several occupied vertical intervals.
 A parent's cross-section at a z slab is the UNION of all active footprints.
 Faces between occupied slabs or adjacent cells are never exported.
 """
 parents=defaultdict(list)
 for b,p,z,h in buildings:parents[str(b.get('parent_id') or b['id'])].append((b,p,z,h))
 output=[]
 for pid,records in parents.items():
  levels=sorted({round(z,9) for _,_,z,_ in records}|{round(z+h,9) for _,_,z,h in records})
  if len(levels)>257:raise ValueError('CPU envelope limit: parent has more than256 distinct z slabs: '+pid)
  slabs=[]
  for lo,hi in zip(levels,levels[1:]):
   middle=(lo+hi)*.5;regions=defaultdict(list)
   for b,p,z,h in records:
    if z<middle<z+h:regions[b['material_id']].append(p)
   materials={mid:unary_union(parts) for mid,parts in regions.items()};occupied=unary_union(list(materials.values()))
   if not occupied.is_valid:raise ValueError('Invalid occupied union for parent: '+pid)
   # Input cells must not overlap with conflicting material labels; resolve at source.
   if sum(p.area for p in materials.values())-occupied.area>max(1e-6,occupied.area*1e-10):raise ValueError('Overlapping contradictory material regions for parent: '+pid)
   slabs.append((occupied,materials))
  buffers=defaultdict(Buffer)
  for k,((lo,hi),(occupied,materials)) in enumerate(zip(zip(levels,levels[1:]),slabs)):
   if occupied.is_empty:continue
   for polygon in polygons(occupied):
    for ring in [polygon.exterior,*polygon.interiors]:
     coords=list(ring.coords)
     for a,b in zip(coords,coords[1:]):
      if len(materials)==1:buffers[next(iter(materials))].wall(a,b,lo,hi);continue
      segment=LineString([a,b]);length=segment.length
      if length<1e-8:continue
      for mid,region in materials.items():
       for part in lines(segment.intersection(region)):
        points=list(part.coords)
        if segment.project(shapely.Point(points[0]))>segment.project(shapely.Point(points[-1])):points.reverse()
        for aa,bb in zip(points,points[1:]):buffers[mid].wall(aa,bb,lo,hi)
   below=slabs[k-1][0] if k else Polygon();above=slabs[k+1][0] if k+1<len(slabs) else Polygon()
   bottom=occupied.difference(below);top=occupied.difference(above)
   for mid,region in materials.items():
    buffers[mid].cap(bottom.intersection(region),lo,False);buffers[mid].cap(top.intersection(region),hi,True)
  for mid,buffer in buffers.items():
   if buffer.faces:output.append((pid,mid,buffer.vertices,buffer.faces))
 return output
