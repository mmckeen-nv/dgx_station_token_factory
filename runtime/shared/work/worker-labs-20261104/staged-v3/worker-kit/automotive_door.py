"""Parametric door assembly. Millimetres, x hinge->latch, y up, z exterior.
Native solids are assembled; exploded positions are viewer metadata only.
Concept engineering: topology, mass and selected packaging checks, not crash/forming validation.
"""
import math,json
from OCP.gp import gp_Pnt,gp_Vec,gp_Dir,gp_Ax2
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism,BRepPrimAPI_MakeCylinder
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps

MATERIALS={'steel':{'density_kg_mm3':7.85e-6,'name':'Steel · nominal density only'},'aluminum':{'density_kg_mm3':2.70e-6,'name':'Aluminum · nominal density only'},'glass':{'density_kg_mm3':2.50e-6,'name':'Glass · nominal density only'},'polymer':{'density_kg_mm3':1.15e-6,'name':'Polymer · nominal density only'},'rubber':{'density_kg_mm3':1.10e-6,'name':'Elastomer · nominal density only'}}

def build_door(api):
 box,wire,loft,cut,translate,save=(api[k] for k in ['box','wire','loft','cut','translate','save'])
 parts=[];meta=[];shapes={}
 def add(name,role,s,material='steel',group='product',explode=(0,0,0),note=''):
  parts.append((name,role,s));g=GProp_GProps();BRepGProp.VolumeProperties_s(s,g);v=abs(g.Mass())
  assert v>0,name+' has no solid volume'
  meta.append(dict(group=group,material=MATERIALS[material]['name'],volume_mm3=round(v,3),mass_kg=round(v*MATERIALS[material]['density_kg_mm3'],4),explode_mm=list(explode),engineering_note=note));shapes[name]=s
  return s
 def surface(fn,nu=25,nv=23,thickness=.8):
  # Closed section loft gives a checked solid. Gauge is along z, explicitly recorded;
  # do not mislabel this as a constant-normal-thickness production surface.
  sections=[]
  for j in range(nv):
   top=[fn(i/(nu-1),j/(nv-1)) for i in range(nu)]
   sections.append(top+[(x,y,z-thickness) for x,y,z in reversed(top)])
  return loft(sections)
 def prism(points,z,depth):
  return BRepPrimAPI_MakePrism(BRepBuilderAPI_MakeFace(wire([(x,y,z) for x,y in points])).Face(),gp_Vec(0,0,depth)).Shape()
 def rounded(x,y,w,h,r=20):
  p=[]
  for cx,cy,start in [(x+w-r,y+h-r,0),(x+r,y+h-r,90),(x+r,y+r,180),(x+w-r,y+r,270)]:
   for k in range(9):
    a=math.radians(start+k*90/8);p.append((cx+r*math.cos(a),cy+r*math.sin(a)))
  return p
 def tube(a,b,r,t):
  d=gp_Vec(gp_Pnt(*a),gp_Pnt(*b));axis=gp_Ax2(gp_Pnt(*a),gp_Dir(d));return cut(BRepPrimAPI_MakeCylinder(axis,r,d.Magnitude()).Shape(),BRepPrimAPI_MakeCylinder(axis,r-t,d.Magnitude()).Shape())
 def rail(a,b,w,d,t=0):
  # Rectangular section follows a genuine 3D centerline, no rendering-only rods.
  vec=[b[i]-a[i] for i in range(3)];L=math.sqrt(sum(v*v for v in vec));v=[q/L for q in vec];n=[-v[1],v[0],0];N=math.sqrt(sum(q*q for q in n));n=[q/N for q in n];m=[v[1]*n[2]-v[2]*n[1],v[2]*n[0]-v[0]*n[2],v[0]*n[1]-v[1]*n[0]]
  def sec(p,W,D):return [tuple(p[i]+sx*n[i]*W/2+sz*m[i]*D/2 for i in range(3)) for sx,sz in [(-1,-1),(1,-1),(1,1),(-1,1)]]
  out=loft([sec(a,w,d),sec(b,w,d)])
  if t:out=cut(out,loft([sec(tuple(a[i]-v[i] for i in range(3)),w-2*t,d-2*t),sec(tuple(b[i]+v[i] for i in range(3)),w-2*t,d-2*t)]))
  return out
 def skinpoint(u,v):
  y=12+638*v;left=24+36*(1-v)**8;right=1124-58*(1-v)**8;x=left+(right-left)*u
  z=12+64*math.sin(math.pi*u)*math.sin(math.pi*v*.90)
  z+=14*math.exp(-((y-550)/36)**2)*math.sin(math.pi*u)
  z-=17*math.exp(-((y-160)/55)**2)*math.sin(math.pi*u)**2
  z-=23*math.exp(-((x-930)/95)**4-((y-556)/31)**4)
  return x,y,z
 outer=surface(skinpoint,37,35,.8)
 handle_hole=rounded(878,544,110,24,10)
 outer=cut(outer,prism(handle_hole,-150,400))
 add('Outer skin · double curvature / shoulder / recessed handle','skin',outer,'steel',explode=(0,0,340),note='0.8 mm z-direction gauge; Class-A appearance and drawability not certified')
 def innerpoint(u,v):
  x=48+1050*u;y=35+590*v
  z=-115+13*math.exp(-((x-580)/65)**2)+9*math.exp(-((y-95)/35)**2)
  return x,y,z
 apertures=[rounded(175,160,345,280,38),rounded(670,180,300,240,34)]
 inner=surface(innerpoint,25,21,1.2)
 for p in apertures:inner=cut(inner,prism(p,-160,100))
 # Pierced service and attachment holes are native booleans.
 for x,y,r in [(115,540,8),(1010,525,8),(560,105,7),(555,525,7),(125,100,7),(1025,100,7)]:inner=cut(inner,BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(x,y,-150),gp_Dir(0,0,1)),r,100).Shape())
 for x,y,w,h in [(166,151,363,298),(661,171,318,258)]:
  lip=cut(prism(rounded(x,y,w,h,42),-116,9),prism(rounded(x+8,y+8,w-16,h-16,34),-117,12))
  fuse=BRepAlgoAPI_Fuse(inner,lip);fuse.Build();inner=fuse.Shape()
 add('Drawn inner panel · two service apertures / pierced datums','inner',inner,explode=(0,0,-290),note='1.2 mm z-direction parent sheet gauge; aperture returns fused into the native panel, not overlapping cosmetic rings')
 # Deep perimeter return: real closed sheet channel around the lower door cavity.
 boundary=[skinpoint(0,j/32)[:2] for j in range(33)]+[skinpoint(1,j/32)[:2] for j in reversed(range(33))]
 def inset_boundary(dx,dy):return [(x+(dx if x<574 else -dx),y+(dy if y<331 else -dy)) for x,y in boundary]
 outline=inset_boundary(7,7);inside=inset_boundary(9,9)
 wall=cut(prism(outline,-114,122),prism(inside,-115,124))
 # Open beltline slot: glazing enters the door cavity here.
 wall=cut(wall,box(105,610,-110,955,45,125))
 add('Deep drawn perimeter return · open beltline','inner',wall,explode=(0,0,-160),note='2 mm perimeter development wall; joins are conceptual lap interfaces')
 flange=cut(prism(inset_boundary(1,1),9.6,1.6),prism(inset_boundary(15,15),8,5))
 add('Outer hem return · perimeter development','hem',flange,explode=(0,0,220),note='Developed return geometry; seam closure and adhesive bead remain design work')
 main_beam=add('Primary intrusion tube · 40 × 2 mm','beam',tube((110,220,-43),(1045,403,-43),20,2),explode=(0,0,100),note='Packaging only; no crashworthiness claim')
 add('Upper reinforcement tube · 28 × 1.5 mm','beam',tube((110,470,-53),(1045,500,-53),14,1.5),explode=(0,0,80))
 for start,end,radius in [((110,220,-43),(1045,403,-43),20),((110,470,-53),(1045,500,-53),14)]:
  vec=gp_Vec(gp_Pnt(*start),gp_Pnt(*end));length=vec.Magnitude();unit=[vec.X()/length,vec.Y()/length,0]
  for t in [30,length-30]:
   center=[start[i]+unit[i]*t for i in range(3)];center[2]=(-115+start[2]+3)/2;depth=(start[2]+3)-(-115)
   a=tuple(center[i]-unit[i]*22 for i in range(3));b=tuple(center[i]+unit[i]*22 for i in range(3))
   mount=rail(a,b,52,depth,3)
   bore=BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(*start),gp_Dir(vec)),radius+.2,length).Shape()
   mount=cut(mount,bore)
   add('Boxed intrusion mount · pierced saddle','bracket',mount,explode=(0,0,90),note='Formed 3 mm mount from inner-panel plane to beam saddle; 0.2 mm radial assembly allowance; joints not load-qualified')

 # Window is tapered, curved and raked inboard at the top; nominal four-millimetre glazing.
 def glasspoint(u,v):
  left=100+205*v;right=1080-55*v;y=656+352*v
  return (left+(right-left)*u,y,-16-53*v+8*math.sin(math.pi*u)*math.sin(math.pi*v))
 glass=add('Raised side glass · compound rake / 4 mm','glass',surface(glasspoint,17,15,4),'glass',explode=(0,70,170))
 corners=[(83,644,-16),(290,1027,-72),(1040,1027,-72),(1100,644,-16)]
 for i in range(3):
  a,b=corners[i],corners[i+1];add(['Front sash / mirror sail side','Roof sash','Rear sash'][i],'sash',rail(a,b,32,24,2),explode=(0,60,-50),note='Hollow 32 × 24 × 2 mm section; corner joint engineering pending')
 # Smaller seal follows glass edge, with visible gap to sash.
 gc=[glasspoint(0,0),glasspoint(0,1),glasspoint(1,1),glasspoint(1,0)]
 for i in range(3):add('Glass run seal '+str(i+1),'seal',tube(gc[i],gc[i+1],5,2),'rubber',explode=(0,65,90))
 for z in [-31,-4]:add('Beltline weatherstrip','seal',rail((105,648,z),(1090,648,z),12,8),'rubber',explode=(0,0,140))
 # Regulator twin rails, sliders and cable drive motor: visible from the service side.
 for x in [335,815]:
  add('Regulator guide rail '+str(x),'mechanism',rail((x,90,-77),(x+12,640,-77),23,12,2),'steel',explode=(0,0,-80))
  add('Glass lift carriage '+str(x),'mechanism',box(x-2,582,-95,42,54,12),'polymer',explode=(0,0,-120))
  add('Lift bridge to raised glass '+str(x),'bracket',rail((x+19,623,-83),(x+19,650,-24),30,5),'steel',explode=(0,0,-110))
  clamp=cut(box(x+4,645,-26,30,24,15),box(x+2,655,-22,34,16,7));add('Glass clamp '+str(x),'seal',clamp,'rubber',explode=(0,0,70))
  for y in [110,620]:add('Regulator cable pulley','mechanism',tube((x+12,y,-72),(x+12,y,-65),11,7),'polymer',explode=(0,0,-95))
 add('Regulator motor housing','motor',BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(588,320,-103),gp_Dir(0,0,1)),43,27).Shape(),'aluminum',explode=(0,0,-180))
 add('Regulator gear cover','mechanism',BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(588,320,-108),gp_Dir(0,0,1)),47,5).Shape(),'polymer',explode=(0,0,-200))
 for a,b in [((347,530,-68),(588,320,-68)),((588,320,-68),(815,110,-68)),((347,110,-68),(827,530,-68))]:add('Regulator cable path','cable',tube(a,b,1.6,.7),'steel',explode=(0,0,-90))
 # Exterior handle cup, separate pull and endcaps aligned with the pierced opening.
 cup=cut(prism(rounded(862,530,144,54,20),-14,20),prism(rounded(870,538,128,38,14),-10,22))
 add('Recessed exterior handle cup','recess',cup,'polymer',explode=(0,0,310))
 add('Exterior pull handle','handle',prism(rounded(878,550,111,13,6),13,10),'aluminum',explode=(0,0,390))
 for x in [879,975]:add('Handle standoff','handle',box(x,550,-9,12,13,22),'aluminum',explode=(0,0,370))
 for y in [140,495]:
  plate=box(28,y,-104,50,78,5)
  for yy in [y+16,y+62]:plate=cut(plate,BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(50,yy,-110),gp_Dir(0,0,1)),6.5,20).Shape())
  add('Hinge reinforcement / pierced plate '+str(y),'bracket',plate,explode=(-100,0,-160))
  add('Hinge connection web '+str(y),'bracket',box(28,y+22,-100,40,28,35),explode=(-125,0,-70))
  add('Hinge knuckle '+str(y),'hardware',tube((30,y+10,-65),(30,y+68,-65),12,4),explode=(-150,0,0))
  add('Hinge pin '+str(y),'hardware',BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(30,y+6,-65),gp_Dir(0,1,0)),7.5,66).Shape(),explode=(-180,0,0))
 latch=box(1040,430,-103,62,112,38)
 latch=cut(latch,box(1070,469,-104,34,34,42))
 add('Latch cassette · striker throat','mechanism',latch,'steel',explode=(150,0,-80))
 add('Latch reinforcement plate','bracket',box(1030,415,-107,77,145,4),explode=(110,0,-180))
 # Matched geometric draw surfaces of the unpierced skin; forming is not solved.
 die_sections=[];punch_sections=[]
 for j in range(25):
  top=[skinpoint(i/32,j/24) for i in range(33)];left,right=top[0],top[-1]
  die_sections.append([(x,y,z-.95) for x,y,z in top]+[(right[0],right[1],-190),(left[0],left[1],-190)])
  punch_sections.append([(x,y,z+.15) for x,y,z in reversed(top)]+[(left[0],left[1],165),(right[0],right[1],165)])
 add('Lower draw surface · geometric clearance only','tool',loft(die_sections),group='tooling',explode=(0,0,-460),note='0.15 mm z-direction nominal gap to 0.8 mm outer sheet; not validated normal clearance')
 add('Upper draw surface · geometric clearance only','core',loft(punch_sections),group='tooling',explode=(0,0,460),note='Unpierced shape; surface matching does not establish drawability')
 checks=[]
 for a,b in [('Primary intrusion tube · 40 × 2 mm','Outer skin · double curvature / shoulder / recessed handle'),('Primary intrusion tube · 40 × 2 mm','Drawn inner panel · two service apertures / pierced datums'),('Raised side glass · compound rake / 4 mm','Primary intrusion tube · 40 × 2 mm'),('Regulator guide rail 335','Primary intrusion tube · 40 × 2 mm'),('Regulator guide rail 815','Upper reinforcement tube · 28 × 1.5 mm')]:
  q=BRepExtrema_DistShapeShape(shapes[a],shapes[b]);q.Perform();assert q.IsDone();gap=q.Value();checks.append(dict(a=a,b=b,gap_mm=round(gap,4),minimum_mm=2,passed=gap>=2));assert gap>=2,(a,b,gap)
 result=save('door-stamp','Front door · engineered assembly study',parts,{'target_envelope_mm':[1150,1040,220],'outer_skin_z_gauge_mm':.8,'inner_skin_z_gauge_mm':1.2,'glass_z_gauge_mm':4,'primary_tube_mm':'40 OD / 2 wall','design_axis':'x hinge to latch; y vertical; z exterior','native_state':'Assembled. Explode is a reversible viewer transform.','mass_method':'CAD solid volume × nominal material density; concept BOM, excludes unmodeled adhesive/fasteners/trim'},['Native 3D assembly with double-curved skin, drawn inner panel, service holes, deep returns, glazing, sash, regulator, reinforcement, hinges and latch.','Topology, component volumes and five selected packaging gaps are checked. This is not an exhaustive clash, tolerance, forming or crash validation.','No material calibration or forming solve has run. Matched tooling surfaces are geometric candidates, not finished production dies.']),meta,checks
 return result
