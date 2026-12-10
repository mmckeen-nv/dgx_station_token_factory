import unittest,math,tempfile,json,hashlib,shutil,sqlite3
from pathlib import Path
from simulations import fspl,blocked,radio,logistics
from publish_worker import R,publish,check,bindings
from publish_special import publish_tree
from collect_publications import collect
class LabTests(unittest.TestCase):
 def test_fspl_known_reference(self):
  self.assertAlmostEqual(fspl(1000,1),92.45);self.assertAlmostEqual(fspl(2000,1)-fspl(1000,1),6.020599913)
 def test_obstruction_geometry(self):
  b={'min':[1,1,1],'max':[2,2,2]};self.assertTrue(blocked([0,1.5,1.5],[3,1.5,1.5],b));self.assertFalse(blocked([0,3,0],[3,3,0],b));self.assertFalse(blocked([0,1.5,1.5],[.5,1.5,1.5],b))
 def test_radio_reproducibility_and_distance(self):
  a=radio(12);b=radio(12);self.assertEqual(a,b);self.assertNotEqual(a['buildings'],radio(13)['buildings']);self.assertAlmostEqual(a['scenarios'][0]['route'][-1]['distance_along_m'],900)
 def test_logistics_conservation(self):
  d=logistics(8)
  for p in d['policies']:
   for f in p['frames']:self.assertEqual(f['released'],f['delivered']+f['in_transit']+f['waiting'])
   for o in p['orders']:
    for leg in o['history']:
     self.assertFalse(any(e['closed'] and e['lane']==leg['lane'] and e['start']<=leg['day']<e['end'] for e in d['events']))
 def test_lane_capacity(self):
  d=logistics(2)
  for p in d['policies']:
   departures={}
   for o in p['orders']:
    for l in o['history']:departures[l['day'],l['lane']]=departures.get((l['day'],l['lane']),0)+o['teu']
   for (_,l),teu in departures.items():self.assertLessEqual(teu,d['lanes'][l]['capacity_teu_day'])
 def result(self,root):
  src=root/'source.py';src.write_text('# reproducible fixture');d={'worker':'opencode-05','run_id':'task-1','kind':'radio','complete':True,'data':json.loads((R/'data/radio.json').read_text()),'sources':[{'path':'source.py','sha256':hashlib.sha256(src.read_bytes()).hexdigest()}]};(root/'lab-result.json').write_text(json.dumps(d));return d
 def test_atomic_last_good_and_worker_identity(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td)/'source';root.mkdir();out=Path(td)/'out';d=self.result(root);first=publish('opencode-05',root,out);before=(out/'opencode-05-latest.json').read_bytes();d['worker']='ubuntu-06';(root/'lab-result.json').write_text(json.dumps(d))
   with self.assertRaises(ValueError):publish('opencode-05',root,out)
   self.assertEqual(before,(out/'opencode-05-latest.json').read_bytes())
 def test_source_hash_gate(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);self.result(root);(root/'source.py').write_text('changed')
   with self.assertRaises(ValueError):publish('opencode-05',root,root/'out')
 def test_security_and_roster(self):
  self.assertEqual(len(bindings()),29);self.assertNotIn('ubuntu-06',bindings());self.assertFalse(any(w.startswith('rt-') for w in bindings()))
 def test_manufacturing_real_shapes(self):
  ps=json.loads((R/'data/manufacturing/projects.json').read_text());self.assertEqual(len(ps),3)
  for p in ps:
   self.assertTrue(all(x['valid_solid_topology'] for x in p['components']));self.assertEqual(hashlib.sha256((R/'data/manufacturing'/p['source_file']).read_bytes()).hexdigest(),p['native_sha256'])
  self.assertEqual(len(ps[2]['components']),266)
 def test_collector_catalog_end_to_end(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);src=root/'src';src.mkdir();self.result(src);store=root/'store';(store/'objects').mkdir(parents=True);db=sqlite3.connect(store/'catalog.sqlite');db.executescript('CREATE TABLE artifacts(id TEXT,task TEXT,sha256 TEXT,size INTEGER,recorded_at TEXT);CREATE TABLE current_artifacts(id TEXT,worker TEXT,task TEXT,path TEXT);')
   for i,p in enumerate(src.iterdir()):
    h=hashlib.sha256(p.read_bytes()).hexdigest();shutil.copy2(p,store/'objects'/h);db.execute('INSERT INTO artifacts VALUES(?,?,?,?,?)',(str(i),'task-1',h,p.stat().st_size,'2026'));db.execute('INSERT INTO current_artifacts VALUES(?,?,?,?)',(str(i),'opencode-05','task-1',p.name))
   db.commit();db.close();r=collect(store,root/'out');self.assertEqual(next(x for x in r['workers'] if x['worker']=='opencode-05')['state'],'published')
 def test_special_executable_gate(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);s=root/'s';s.mkdir();a=root/'a';a.mkdir();(s/'space.html').write_text('reviewed');(s/'fleet-data.json').write_text(json.dumps({'missions':[{'id':str(i)} for i in range(30)]}));(a/'trusted-assets.json').write_text(json.dumps({'space.html':hashlib.sha256(b'reviewed').hexdigest()}));publish_tree('ubuntu-02',s,a,root/'out');before=(root/'out/ubuntu-02-latest.json').read_bytes();(s/'space.html').write_text('unreviewed executable')
   with self.assertRaises(ValueError):publish_tree('ubuntu-02',s,a,root/'out')
   self.assertEqual(before,(root/'out/ubuntu-02-latest.json').read_bytes())
 def test_binding_install_requires_hold_and_preserves_source(self):
  from stage_bindings import apply
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);(root/'inputs').mkdir();(root/'inputs/STANDING-BRIEF.md').write_text('Existing instructions')
   self.assertFalse(apply('opencode-05',root,'sandbox')['starts_work'])
   with self.assertRaises(ValueError):apply('opencode-05',root,'sandbox',True)
   (root/'STOP').write_text('operator hold');apply('opencode-05',root,'sandbox',True)
   self.assertTrue((root/'STOP').exists());self.assertTrue((root/'workspace/lab-kit/scene-example.json').exists());self.assertIn('Existing instructions',(root/'inputs/STANDING-BRIEF.md').read_text())
   with self.assertRaises(ValueError):apply('ubuntu-06',root,'linux-vm',True)
 def test_assignment_enabled_only_for_explicit_binding(self):
  from lab_contract import assignment
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);(root/'inputs').mkdir();w={'root':td,'id':'opencode-05','project':'radio'}
   self.assertIsNone(assignment(w,1));(root/'inputs/LAB-BINDING.json').write_text(json.dumps({'enabled':False}));self.assertIsNone(assignment(w,1))
   (root/'inputs/LAB-BINDING.json').write_text(json.dumps({'enabled':True,'worker':'opencode-05','title':'Urban radio'}));(root/'inputs/LAB-BRIEF.md').write_text('Compute real links');self.assertTrue(assignment(w,1)['lab_release'])
if __name__=='__main__':unittest.main(verbosity=2)
