import unittest,math
from shapely.geometry import Polygon
from mesh_envelope import envelope_meshes

def box(name,xy,z,h,mat='concrete',parent='p'):
 p=Polygon(xy);return ({'id':name,'parent_id':parent,'material_id':mat},p,z,h)
def square(x0,y0,x1,y1):return [(x0,y0),(x1,y0),(x1,y1),(x0,y1)]
def triangles(meshes):return [(mid,[verts[i] for i in face]) for _,mid,verts,faces in meshes for face in faces]
def normal(t):
 a,b,c=t;u=[b[i]-a[i] for i in range(3)];v=[c[i]-a[i] for i in range(3)];return [u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0]]
def area(t):return math.sqrt(sum(x*x for x in normal(t)))*.5
def volume(meshes):
 return sum(sum(t[0][i]*normal(t)[i] for i in range(3))/6 for _,t in triangles(meshes))
class EnvelopeTests(unittest.TestCase):
 def test_adjacent_no_internal_wall(self):
  m=envelope_meshes([box('a',square(0,0,5,10),0,10),box('b',square(5,0,10,10),0,10)])
  self.assertAlmostEqual(sum(area(t) for _,t in triangles(m)),600);self.assertAlmostEqual(volume(m),1000)
  self.assertFalse(any(all(abs(v[0]-5)<1e-8 for v in t) for _,t in triangles(m)))
 def test_stacked_no_internal_floor(self):
  m=envelope_meshes([box('a',square(0,0,10,10),0,5),box('b',square(0,0,10,10),5,5)])
  self.assertAlmostEqual(sum(area(t) for _,t in triangles(m)),600);self.assertAlmostEqual(volume(m),1000)
  self.assertFalse(any(all(abs(v[2]-5)<1e-8 for v in t) for _,t in triangles(m)))
 def test_raised_underside_and_gap(self):
  m=envelope_meshes([box('a',square(0,0,10,10),0,2),box('b',square(0,0,10,10),5,5)])
  tris=triangles(m);self.assertAlmostEqual(volume(m),700)
  for z in [0,2,5,10]:self.assertAlmostEqual(sum(area(t) for _,t in tris if all(abs(v[2]-z)<1e-8 for v in t)),100)
  self.assertTrue(all(normal(t)[2]<0 for _,t in tris if all(v[2]==5 for v in t)))
  self.assertFalse(any(min(v[2] for v in t)<5 and max(v[2] for v in t)>2 for _,t in tris))
 def test_step_exposed_wall_only(self):
  m=envelope_meshes([box('a',square(0,0,5,10),0,5),box('b',square(5,0,10,10),0,10)])
  step=[t for _,t in triangles(m) if all(v[0]==5 for v in t)]
  self.assertAlmostEqual(sum(area(t) for t in step),50);self.assertTrue(all(min(v[2] for v in t)>=5 for t in step))
 def test_material_regions_preserved(self):
  m=envelope_meshes([box('a',square(0,0,5,10),0,10,'brick'),box('b',square(5,0,10,10),0,10,'glass')])
  self.assertEqual({mid for _,mid,_,_ in m},{'brick','glass'})
  for material in ['brick','glass']:self.assertAlmostEqual(sum(area(t) for mid,t in triangles(m) if mid==material),300)
  self.assertFalse(any(all(v[0]==5 for v in t) for _,t in triangles(m)))
 def test_courtyard_roof_and_bottom(self):
  p=Polygon(square(0,0,10,10),[square(3,3,7,7)]);m=envelope_meshes([({'id':'b','parent_id':'p','material_id':'brick'},p,2,5)])
  for z in [2,7]:self.assertAlmostEqual(sum(area(t) for _,t in triangles(m) if all(v[2]==z for v in t)),84)
 def test_conflicting_overlaps_fail(self):
  with self.assertRaisesRegex(ValueError,'contradictory'):envelope_meshes([box('a',square(0,0,10,10),0,10,'brick'),box('b',square(5,0,15,10),0,10,'glass')])
if __name__=='__main__':unittest.main(verbosity=2)
