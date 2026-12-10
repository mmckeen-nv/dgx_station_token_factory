#!/usr/bin/env python3
"""Analytic CPU-tool checks only. Outputs must never be published as worker experiments."""
import cmath,json,math,pathlib,time,unittest
from city_radio import simulate,C,ground_height,position_agl,building_mesh,validate_city,GEOMETRY_REVISION
from shapely.geometry import Polygon
OUT=pathlib.Path(__file__).parent/'validation';OUT.mkdir(exist_ok=True)
RESULTS={}

def scene(surfaces=None):
 return {'schema_version':1,'id':'toolkit-analytic-fixture','units':'m','bounds':[-100,-100,100,100],'materials':[{'id':'metal','itu_type':'metal','thickness_m':.1,'provenance':'assumed','source':'analytic verification fixture'},{'id':'glass','itu_type':'glass','thickness_m':.01,'provenance':'assumed','source':'ITU model analytic verification fixture'}],'buildings':[],'validation_surfaces':surfaces or []}
def plane(material='metal'):
 return {'material_id':material,'vertices_m':[[0,-100,0],[0,100,0],[0,100,100],[0,-100,100]],'faces':[[0,1,2],[0,2,3]]}
def config(tx,rx,depth=1,reflection=True,refraction=False,samples=10000):
 return {'experiment_id':'toolkit-validation','hypothesis':'Verify known geometric and analytic invariants, not a worker research result.','frequency_hz':3.5e9,'transmitters':[{'id':'tx','position_m':tx,'power_dbm':0}],'receivers':[{'id':'rx'+str(i),'position_m':p} for i,p in enumerate(rx)],'solver':{'max_depth':depth,'samples_per_src':samples,'max_num_paths_per_src':4096,'seed':42,'specular_reflection':reflection,'refraction':refraction,'diffraction':False}}
def save(name,result):
 RESULTS[name]={'runtime_s':result['solver']['runtime_s'],'paths':result['solver']['path_count'],'backend':result['solver']['backend']}
 (OUT/(name+'.json')).write_text(json.dumps(result,indent=2)+'\n')
def fspl(d,f=3.5e9):return 20*math.log10(4*math.pi*d*f/C)
class PhysicsChecks(unittest.TestCase):
 def test_01_friis_distance_delay(self):
  r=simulate(scene(),config([0,0,10],[[10,0,10],[20,0,10],[100,0,10]],depth=0,reflection=False));save('friis',r)
  for d,rx in zip([10,20,100],r['receivers']):
   self.assertAlmostEqual(rx['path_loss_db'],fspl(d),delta=.03);self.assertEqual(len(rx['paths']),1);p=rx['paths'][0];self.assertEqual(p['interaction_types'],[]);self.assertAlmostEqual(p['delay_s'],d/C,delta=1e-11)
  RESULTS['friis']['max_error_db']=max(abs(rx['path_loss_db']-fspl(d)) for d,rx in zip([10,20,100],r['receivers']))
 def test_02_metal_reflection_image_method(self):
  r=simulate(scene([plane()]),config([10,-5,10],[[10,5,10]]));save('reflection',r)
  paths=[p for p in r['receivers'][0]['paths'] if p['interaction_types']==['reflection']];self.assertEqual(len(paths),1);p=paths[0];self.assertLess(math.dist(p['vertices_m'][1],[0,0,10]),1e-3);self.assertAlmostEqual(p['loss_db'],fspl(math.sqrt(500)),delta=.1);self.assertAlmostEqual(p['delay_s'],math.sqrt(500)/C,delta=1e-11)
  RESULTS['reflection']['image_point_error_m']=math.dist(p['vertices_m'][1],[0,0,10]);RESULTS['reflection']['metal_image_loss_error_db']=p['loss_db']-fspl(math.sqrt(500))
 def test_03_blocked_direct_ray(self):
  r=simulate(scene([plane()]),config([-10,0,10],[[10,0,10]],depth=0,reflection=False));save('blocked',r);self.assertIsNone(r['receivers'][0]['received_power_dbm']);self.assertEqual(r['receivers'][0]['paths'],[])
 def test_04_glass_slab_transmission(self):
  r=simulate(scene([plane('glass')]),config([-10,0,10],[[10,0,10]],reflection=False,refraction=True));save('glass',r)
  paths=[p for p in r['receivers'][0]['paths'] if p['interaction_types']==['refraction']];self.assertEqual(len(paths),1);p=paths[0]
  eps0=8.8541878128e-12;freq=3.5e9;eps=6.31-1j*(.0036*(freq/1e9)**1.3394)/(2*math.pi*freq*eps0);n=cmath.sqrt(eps);q=(1-n)/(1+n);phase=cmath.exp(-1j*2*math.pi*freq/C*n*.01);t=(1-q*q)*phase/(1-q*q*phase*phase);loss=fspl(20)-10*math.log10(abs(t)**2)
  self.assertAlmostEqual(p['loss_db'],loss,delta=.1);self.assertGreater(p['loss_db'],fspl(20));RESULTS['glass']['analytic_loss_db']=loss;RESULTS['glass']['loss_error_db']=p['loss_db']-loss
 def test_05_sampling_repeatability(self):
  a=simulate(scene([plane()]),config([10,-5,10],[[10,5,10]],samples=2000));b=simulate(scene([plane()]),config([10,-5,10],[[10,5,10]],samples=4000));save('repeat_a',a);save('repeat_b',b);self.assertEqual(a['solver']['path_count'],b['solver']['path_count']);self.assertAlmostEqual(a['receivers'][0]['received_power_dbm'],b['receivers'][0]['received_power_dbm'],delta=.001)
 def test_06_terrain_mesh_and_position(self):
  c=scene();c['terrain']={'bounds':[-10,-10,10,10],'nx':2,'ny':2,'heights_m':[[0,10],[10,20]],'material_id':'metal','resolution_note':'analytic ramp fixture'};self.assertEqual(ground_height(c,0,0),10);self.assertEqual(position_agl(c,0,0,2),[0,0,12]);r=simulate(c,config([-5,0,15],[[5,0,25]],depth=0,reflection=False));save('terrain',r);self.assertEqual(r['solver']['triangles'],2);self.assertEqual(len(r['receivers'][0]['paths']),1)
  c['terrain']['heights_m']=[[0,0],[0,20]];self.assertEqual(ground_height(c,0,0),10);self.assertEqual(ground_height(c,5,-5),5)
 def test_07_real_3d_height_and_geometry_guard(self):
  c=scene();c['buildings']=[{'id':'b','footprint':[[90,-5],[100,-5],[100,5],[90,5]],'height_m':15,'base_z_m':0,'height_source':'analytic fixture','material_id':'metal'}]
  cfg=config([0,0,20],[[110,0,10]],depth=0,reflection=False);r=simulate(c,cfg);save('height',r);self.assertIsNone(r['receivers'][0]['received_power_dbm'])
  cfg['receivers'][0]['position_m']=[95,0,10]
  with self.assertRaisesRegex(ValueError,'inside/on'):simulate(c,cfg)
 def test_08_concave_courtyard_roof(self):
  p=Polygon([(0,0),(10,0),(10,10),(0,10)],holes=[[(3,3),(3,7),(7,7),(7,3)]]);verts,faces=building_mesh(p,0,5);roofs=[f for f in faces if all(verts[i][2]==5 for i in f)];area=sum(Polygon([verts[i][:2] for i in f]).area for f in roofs);self.assertAlmostEqual(area,p.area,places=8)
 def test_09_edge_diffraction_reaches_shadow(self):
  wall=plane();wall['vertices_m']=[[0,-2,0],[0,2,0],[0,2,20],[0,-2,20]]
  cfg=config([-10,0,10],[[10,0,10]],samples=20000);cfg['solver'].update({'diffraction':True,'edge_diffraction':True})
  r=simulate(scene([wall]),cfg);save('diffraction',r)
  rays=[p for p in r['receivers'][0]['paths'] if 'diffraction' in p['interaction_types']]
  self.assertGreater(len(rays),0);self.assertTrue(all(p['delay_s']>20/C for p in rays));RESULTS['diffraction']['scope']='Known-shadow path existence and longer-than-direct delay only; no independent diffraction-amplitude calibration'
 def test_10_multiple_transmitters_and_receivers(self):
  cfg=config([0,0,10],[[10,0,10],[90,0,10]],depth=0,reflection=False);cfg['transmitters'].append({'id':'tx2','position_m':[100,0,10],'power_dbm':10})
  r=simulate(scene(),cfg);save('multi_device',r);self.assertEqual(r['solver']['path_count'],4)
  for rx,distances in zip(r['receivers'],[[10,90],[90,10]]):
   self.assertEqual(len(rx['links']),2);self.assertEqual(len(rx['paths']),2)
   for link,d,power in zip(rx['links'],distances,[0,10]):self.assertAlmostEqual(link['received_power_dbm'],power-fspl(d),delta=.03)
  self.assertEqual(r['receivers'][0]['serving_tx_id'],'tx');self.assertEqual(r['receivers'][1]['serving_tx_id'],'tx2')
 def test_11_all_invalid_positions_reported(self):
  c=scene();c['ground']={'material_id':'metal','z_m':0};c['buildings']=[{'id':'b','footprint':[[20,-5],[30,-5],[30,5],[20,5]],'height_m':15,'base_z_m':0,'height_source':'analytic fixture','material_id':'metal'}]
  cfg=config([0,0,10],[[10,0,-1],[25,0,10]])
  with self.assertRaises(ValueError) as caught:simulate(c,cfg)
  message=str(caught.exception);self.assertIn('rx0 is on/below ground',message);self.assertIn('rx1 is inside/on building:b',message);self.assertIn('ground_z_m=0.0000',message);self.assertIn('roof_z_m=15.0000',message)
 def test_12_deprecated_city_rejected(self):
  c=scene();c['id']='boston';c['data_release']='Overture source'
  with self.assertRaisesRegex(ValueError,'Deprecated city geometry'):validate_city(c,3.5e9)
 def test_13_source_interval_consistency(self):
  c=scene();c.update(id='boston',data_release='Overture source',geometry_revision=GEOMETRY_REVISION);b={'id':'cell','parent_id':'parent','footprint':[[0,0],[10,0],[10,10],[0,10]],'material_id':'metal','height_source':'analytic guard fixture','height_m':8,'base_z_m':2,'ground_z_m':0,'bottom_above_ground_m':2,'roof_above_ground_m':10,'vertical_geometry_revision':GEOMETRY_REVISION,'source_parts':[{'normalized_interval_m':[2,10],'semantics':'analytic fixture'}]};c['buildings']=[b];self.assertEqual(len(validate_city(c,3.5e9)[1]),1);b['height_m']=10
  with self.assertRaisesRegex(ValueError,'Inconsistent occupied'):validate_city(c,3.5e9)
 def test_14_scalar_orientation_rejected_clearly(self):
  cfg=config([0,0,10],[[10,0,10]],depth=0,reflection=False);cfg['transmitters'][0]['orientation_rad']=0
  with self.assertRaisesRegex(ValueError,'orientation_rad requires'):simulate(scene(),cfg)
 def test_15_batched_receivers_preserve_known_physics(self):
  cfg=config([10,-5,10],[[10,1+i,10] for i in range(5)],samples=4000);cfg['solver']['receiver_batch_size']=8;a=simulate(scene([plane()]),cfg)
  cfg['solver']['receiver_batch_size']=1;b=simulate(scene([plane()]),cfg)
  self.assertEqual(a['solver']['path_count'],b['solver']['path_count']);self.assertEqual(len(b['solver']['receiver_batches']),5)
  for x,y in zip(a['receivers'],b['receivers']):self.assertAlmostEqual(x['received_power_dbm'],y['received_power_dbm'],delta=.001);self.assertEqual(x['computed_path_count'],y['computed_path_count'])
  self.assertEqual(a['solver']['path_depth_histogram'],b['solver']['path_depth_histogram'])
 def test_16_bulk_probes_match_mesh_terrain(self):
  from city_radio import probe_points
  c=scene();c['terrain']={'bounds':[-10,-10,10,10],'nx':2,'ny':2,'heights_m':[[0,0],[0,20]],'material_id':'metal'}
  r=probe_points(c,[{'id':'a','position_m':[0,0,12]},[5,-5]])
  self.assertEqual(r['points'][0]['ground_z_m'],10);self.assertEqual(r['points'][1]['ground_z_m'],5);self.assertEqual(r['points'][0]['id'],'a')
 def test_17_candidate_capacity_diagnostic(self):
  cfg=config([10,-5,10],[[10,5,10]]);cfg['solver']['max_num_paths_per_src']=1
  r=simulate(scene([plane()]),cfg);g=r['solver']['candidate_generation'];self.assertEqual(g['candidate_capacity_per_transmitter'],1);self.assertTrue(g['per_transmitter'][0]['capacity_reached']);self.assertEqual(g['generated_candidates'],1)
 def test_18_unresolved_specular_candidates_are_counted(self):
  r=simulate(scene([plane()]),config([10,-5,10],[[10,5,10]]));g=r['solver']['candidate_generation']
  self.assertGreaterEqual(g['generated_candidates'],r['solver']['path_count']);self.assertGreaterEqual(g['generated_candidates'],2);self.assertEqual(g['method'],'stored-candidate-slots-v2')
if __name__=='__main__':
 begin=time.perf_counter();suite=unittest.defaultTestLoader.loadTestsFromTestCase(PhysicsChecks);result=unittest.TextTestRunner(verbosity=2).run(suite);receipt={'scope':'Operator analytic toolkit validation; not worker-generated city research','success':result.wasSuccessful(),'tests':result.testsRun,'runtime_s':time.perf_counter()-begin,'cases':RESULTS};(OUT/'receipt.json').write_text(json.dumps(receipt,indent=2)+'\n');raise SystemExit(0 if result.wasSuccessful() else 1)
