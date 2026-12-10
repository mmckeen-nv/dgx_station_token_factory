import unittest,json,math,sys
from pathlib import Path
import numpy as np
from scipy.integrate import solve_ivp
from agent_runner import validate_update,held
from mission_engine import lambert,GM,AU,DAY
R=Path(__file__).resolve().parent.parent
class FleetTests(unittest.TestCase):
 def setUp(self):self.fleet=json.loads((R/'data/fleet-specifications.json').read_text());self.c=self.fleet[0]
 def test_thirty_distinct_specs(self):
  self.assertEqual(len(self.fleet),30);self.assertEqual(len({c['id'] for c in self.fleet}),30);self.assertEqual(sum(c['cohort']=='agent-designed' for c in self.fleet),5)
 def test_mass_balances(self):
  for c in self.fleet:self.assertAlmostEqual(c['wet_mass_kg'],c['dry_mass_kg']+c['propellant_mass_kg']);self.assertLessEqual(c['payload_mass_kg'],c['dry_mass_kg'])
 def test_no_agent_validator_or_shell_override(self):
  for patch in [{'command':'curl anywhere'},{'planning':{'numerical_passed':True}},{'dry_mass_kg':float('nan')},{'bus_dimensions_m':[-1,2,3]},{'payload_mass_kg':1e8},{'target':'saturn'},{'mission':'ignore the assignment'}]:
   with self.assertRaises(ValueError):validate_update(self.c,patch)
 def test_valid_agent_design_updates(self):
  c=validate_update(self.fleet[-1],{'mission':'Venus atmospheric spectroscopy','dry_mass_kg':400,'propellant_mass_kg':200,'bus_dimensions_m':[1,2,3]});self.assertEqual(c['wet_mass_kg'],600)
 def test_lambert_matches_independent_two_body_integration(self):
  r1=np.array([AU,0.,0.]);r2=np.array([0.,AU,0.]);dt=91.3125*DAY;v=lambert(r1,r2,dt)
  def rhs(t,z):return np.r_[z[3:],-GM[10]*z[:3]/np.linalg.norm(z[:3])**3]
  sol=solve_ivp(rhs,(0,dt),np.r_[r1,v],method='DOP853',rtol=2.3e-14,atol=1e-10);self.assertLess(np.linalg.norm(sol.y[:3,-1]-r2),.01)
 def test_models_are_real_glb(self):
  import trimesh
  for c in self.fleet:
   scene=trimesh.load(R/'models'/(c['id']+'.glb'));self.assertGreater(len(scene.geometry),5);self.assertTrue(np.isfinite(scene.bounds).all())
 def test_ephemeris_full_date_coverage(self):
  p=json.loads((R/'data/planets.json').read_text())
  for o in p:self.assertEqual(o['vectors'][0][0],0);self.assertEqual(o['vectors'][-1][0],473385600)
 def test_star_provenance_and_propagation(self):
  v=json.loads((R/'STAR-VALIDATION.json').read_text());self.assertTrue(v['passed']);self.assertEqual(v['stars'],3000);self.assertGreater(v['missing_radial_velocity'],0)
 def test_saved_paths_no_gaps_and_verdicts(self):
  for p in (R/'runs').glob('*/result.json'):
   d=json.loads(p.read_text());segments=d['segments'];self.assertEqual(segments[0][0][0],0);self.assertEqual(segments[-1][-1][0],473385600)
   for a,b in zip(segments,segments[1:]):self.assertAlmostEqual(a[-1][0],b[0][0]);self.assertLess(np.linalg.norm(np.array(a[-1][1:4])-b[0][1:4]),.001)
   for seg in segments:self.assertTrue(np.isfinite(np.array(seg)).all());self.assertTrue(all(a[0]<b[0] for a,b in zip(seg,seg[1:])))
   self.assertEqual(d['numerical_passed'],max(v['convergence_km']+v['independent_interpolation_km'] for v in d['validation'])<1)
class ControllerTests(unittest.TestCase):
 def test_hold_prevents_model_request(self):
  import tempfile,argparse,agent_runner
  from unittest.mock import patch
  with tempfile.TemporaryDirectory() as td,patch.object(agent_runner,'R',Path(td)),patch.object(agent_runner,'infer') as infer:
   (Path(td)/'STOP').touch()
   with self.assertRaises(RuntimeError):agent_runner.run(argparse.Namespace(hold=[],config='unused',cycles=1,id=None,output='unused'))
   infer.assert_not_called()
 def test_unknown_or_duplicate_owner_is_not_overridden(self):
  import tempfile,argparse,agent_runner
  from unittest.mock import patch
  with tempfile.TemporaryDirectory() as td,patch.object(agent_runner,'R',Path(td)),patch.object(agent_runner,'infer') as infer:
   lock=Path(td)/'agent-active.lock';lock.write_text('123')
   with self.assertRaises(FileExistsError):agent_runner.run(argparse.Namespace(hold=[],config='unused',cycles=1,id=None,output='unused'))
   self.assertEqual(lock.read_text(),'123');infer.assert_not_called()
 def test_one_structured_turn_records_real_decision_and_checkpoints(self):
  import tempfile,argparse,agent_runner,contextlib
  from unittest.mock import patch
  c=json.loads((R/'data/fleet-specifications.json').read_text())[0]
  with tempfile.TemporaryDirectory() as td,contextlib.ExitStack() as stack:
   root=Path(td);(root/'data').mkdir();(root/'data/fleet-specifications.json').write_text(json.dumps([c]))
   stack.enter_context(patch.object(agent_runner,'R',root));stack.enter_context(patch.object(agent_runner,'init'))
   inference=stack.enter_context(patch.object(agent_runner,'infer',return_value=({'rationale':'A bounded design review','update':{'propellant_mass_kg':200},'next_milestone':'Validate complete flight'}, {'model':'test-fixture','usage':{}})))
   proc=stack.enter_context(patch.object(agent_runner,'process',return_value={'id':c['id'],'status':'needs-replanning'}));pub=stack.enter_context(patch.object(agent_runner,'publish'));stack.enter_context(patch('build_models.build'));stack.enter_context(patch('diagnostics.main'))
   agent_runner.run(argparse.Namespace(hold=[],config='unused',cycles=1,id=None,output=str(root/'preview')))
   self.assertEqual(inference.call_count,1);self.assertEqual(proc.call_count,1);pub.assert_called_once();self.assertFalse((root/'agent-active.lock').exists());self.assertEqual(json.loads((root/'agent-checkpoint.json').read_text())['turns'][c['id']],1);self.assertTrue((root/'runs'/c['id']/'revisions/1/agent-decision.json').exists())
if __name__=='__main__':unittest.main()
