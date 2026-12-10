import unittest,tempfile,json,hashlib
from pathlib import Path
from engineering_gate import validate_engineering
R=Path(__file__).resolve().parents[1]
class EngineeringTests(unittest.TestCase):
 def fixture(self,r):
  (r/'evidence.txt').write_text('actual fixture bytes');h=hashlib.sha256((r/'evidence.txt').read_bytes()).hexdigest()
  d={'project_id':'verification-01','status':'completed','fidelity':'analytical-verification','hypothesis':'A fixed benchmark conserves load','next_experiment_reason':'Refine after the error check','solver':{'name':'fixture','version':'test','command':'test-only','exit_code':0},'artifacts':[{'role':k,'path':'evidence.txt','sha256':h} for k in ['source','parameters','results','validation','provenance','solver-log']],'verification':[{'observable':'force balance','units':'N','error':.01,'tolerance':.1,'criterion_origin':'preregistered fixture'}]}
  (r/'engineering-run.json').write_text(json.dumps(d));return d,{'campaign_project':{'id':'verification-01','family':'verification'}}
 def test_approval_cannot_be_claimed_by_agent(self):
  with tempfile.TemporaryDirectory() as t:
   r=Path(t);d,c=self.fixture(r);d['fidelity']='calibrated-in-scope';(r/'engineering-run.json').write_text(json.dumps(d))
   with self.assertRaisesRegex(ValueError,'approval missing'):validate_engineering(r,c,r/'host-approved')
 def test_geometry_is_only_a_checkpoint(self):
  with tempfile.TemporaryDirectory() as t:
   r=Path(t);d,c=self.fixture(r);d['fidelity']='geometry-only';(r/'engineering-run.json').write_text(json.dumps(d))
   with self.assertRaises(FileNotFoundError):validate_engineering(r,c,r/'approved')
 def test_failed_verification_cannot_complete(self):
  with tempfile.TemporaryDirectory() as t:
   r=Path(t);d,c=self.fixture(r);d['verification'][0]['error']=2;(r/'engineering-run.json').write_text(json.dumps(d))
   with self.assertRaisesRegex(ValueError,'Verification failed'):validate_engineering(r,c,r/'approved')
 def test_prerequisite_remains_incomplete(self):
  with tempfile.TemporaryDirectory() as t:
   r=Path(t);d,c=self.fixture(r);d['status']='blocked-prerequisite';(r/'engineering-run.json').write_text(json.dumps(d))
   with self.assertRaises(FileNotFoundError):validate_engineering(r,c,r/'approved')
 def test_door_is_a_deep_assembly_not_a_sheet(self):
  p=next(p for p in json.loads((R/'data/manufacturing/projects.json').read_text()) if p['id']=='door-stamp')
  product=[c for c in p['components'] if c['group']=='product']
  roles={c['role'] for c in product}
  self.assertTrue({'skin','inner','glass','beam','sash','mechanism','hardware','handle','hem'}.issubset(roles))
  self.assertGreater(max(c['upper'][2] for c in product)-min(c['lower'][2] for c in product),150)
  skin=next(c for c in product if c['role']=='skin');self.assertGreater(skin['upper'][2]-skin['lower'][2],50)
  self.assertTrue(all(c['volume_mm3']>0 and c['mass_kg']>0 for c in product))
  self.assertEqual(p['source_file'],'door-assembly.step')
  self.assertTrue(all(c['passed'] and c['gap_mm']>=c['minimum_mm'] for c in p['packaging_checks']))
  self.assertAlmostEqual(sum(c['mass_kg'] for c in product),p['product_mass_kg'],places=2)
 def test_catalog_unique_scoped_and_substantial(self):
  projects=json.loads((R/'campaigns/projects.json').read_text())['projects'];self.assertEqual(len(projects),62);self.assertEqual(len({x['id'] for x in projects}),62)
  self.assertFalse(any(x['owner']=='ubuntu-06' or x['owner'].startswith('rt-') for x in projects))
  self.assertTrue(all(x['required_data'] and x['required_fields'] and len(x['stages'])>=8 for x in projects))
 def test_project_selection_stays_stable_across_continuation(self):
  from lab_contract import assignment
  with tempfile.TemporaryDirectory() as t:
   r=Path(t);(r/'inputs').mkdir();(r/'inputs/LAB-BRIEF.md').write_text('Staged');(r/'inputs/LAB-BINDING.json').write_text(json.dumps({'worker':'openclaw-05','enabled':True,'title':'Forming','release_root':str(R)}));w={'id':'openclaw-05','root':t,'project':'manufacturing'}
   a=assignment(w,1);self.assertEqual(a['campaign_project'],assignment(w,1)['campaign_project']);self.assertNotEqual(a['campaign_project']['id'],assignment(w,2)['campaign_project']['id'])
 def test_unready_engineering_activation_blocked(self):
  from stage_bindings import apply
  with tempfile.TemporaryDirectory() as t:
   r=Path(t);(r/'inputs').mkdir();(r/'inputs/STANDING-BRIEF.md').write_text('Old work');(r/'STOP').write_text('Real test hold')
   with self.assertRaisesRegex(ValueError,'readiness'):apply('openclaw-05',r,'sandbox',True)
   self.assertFalse((r/'inputs/LAB-BINDING.json').exists())
if __name__=='__main__':unittest.main()
