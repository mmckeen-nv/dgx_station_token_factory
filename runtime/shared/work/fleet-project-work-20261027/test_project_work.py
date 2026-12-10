import unittest,tempfile,pathlib,json,struct,sys
from unittest.mock import patch
import cases,project_work
from artifact_service import Catalog
class Projects(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=pathlib.Path(self.tmp.name);self.w={'id':'hermes-01','runtime':'hermes','project':'scheduler','brief':'capacity','root':self.root/'workers/hermes-01','container':'owned'};self.w['root'].mkdir(parents=True)
 def test_frozen_cases_survive_activation(self):
  p=self.w['root']/'inputs/job-000001.json';p.parent.mkdir();p.write_text(json.dumps({'sequence':1,'project':'scheduler','legacy':True}));(self.root/'project-work-config.json').write_text('{"enabled":true}');self.assertTrue(cases.make(self.w,1)['legacy']);self.assertEqual(cases.make(self.w,2)['kind'],'project-release')
 def test_releases_cover_real_projects_and_distinct_scenarios(self):
  for project in ('scheduler','atlas','workshop','fieldbox'):
   c=project_work.generate({**self.w,'project':project},5,cases.make_basic);self.assertGreaterEqual(len(c['milestones']),5);self.assertGreaterEqual(len(c['scenarios']),3);self.assertIn('artifact-manifest.json',c['instruction']);self.assertNotEqual(c['scenarios'][0]['seed'],c['scenarios'][1]['seed'])
 def test_mesh_validates_real_binary_and_rejects_fake(self):
  p=self.root/'model.stl';p.write_bytes(b'STL');self.assertRaises(ValueError,project_work.mesh_bounds,p)
  p.write_bytes(b'\0'*80+struct.pack('<I',1)+struct.pack('<12fH',0,0,1,0,0,0,1,0,0,0,1,1,0));self.assertEqual(project_work.mesh_bounds(p),([0,0,0],[1,1,1]))
 def test_manifest_cannot_escape_or_publish_symlinks(self):
  (self.root/'outside.txt').write_text('secret');p=self.root/'release';p.mkdir();(p/'link.txt').symlink_to(self.root/'outside.txt');self.assertRaises(ValueError,project_work.safe_file,p,'../outside.txt');self.assertRaises(ValueError,project_work.safe_file,p,'link.txt')
 def test_missing_project_is_incomplete_not_accepted(self):
  c=project_work.generate(self.w,1,cases.make_basic);self.assertRaises(FileNotFoundError,project_work.validate,self.w,'job-000001',c,cases.verify_case,cases.make_basic)
 def test_withheld_oracle_rejects_wrong_implementation(self):
  c=project_work.generate(self.w,1,cases.make_basic);p=self.w['root']/'workspace/deliverables/job-000001';(p/'tests').mkdir(parents=True);(p/'src').mkdir()
  files={'result.json':json.dumps({'task':'job-000001'}),'README.md':'usage '*100,'report.md':'measured findings '*100,'findings.md':'analysis '*30,'plan.json':json.dumps({'milestones':[{'status':'done'}]*6}),'tests/results.json':json.dumps({'commands':['python tests.py'],'observations':['tested']}),'src/solution.py':'def solve(case, corpus): return {}','index.html':'<html>Results</html>'}
  evidence=[]
  for case in c['scenarios']:evidence.append({'case_id':case['case_id'],'evidence':{'policies':{policy:cases.simulate(case['jobs'],policy,case['quantum']) for policy in ('fifo','sjf','round_robin')}}})
  files['evidence.json']=json.dumps({'scenarios':evidence});files['artifact-manifest.json']=json.dumps({'summary':'Project release','artifacts':[{'path':n} for n in files]})
  for name,content in files.items():(p/name).write_text(content)
  from types import SimpleNamespace
  with patch.object(project_work.subprocess,'run',return_value=SimpleNamespace(returncode=0,stdout='PROJECT_CHECK:'+json.dumps([{}]*6),stderr='')):
   self.assertRaises(KeyError,project_work.validate,self.w,'job-000001',c,cases.verify_case,cases.make_basic)
 def test_catalog_preserves_versions_and_reverts(self):
  c=Catalog(self.root,self.root/'store');self.addCleanup(c.db.close);p=self.root/'release';p.mkdir();f=p/'report.md';f.write_text('first');c.publish('hermes-01','job-000001',p,f);f.write_text('second');c.publish('hermes-01','job-000001',p,f);f.write_text('first');c.publish('hermes-01','job-000001',p,f);rows=c.artifacts('hermes-01','job-000001');self.assertEqual(len(rows),2);latest=next(x for x in rows if x['latest']);obj,*_=c.asset(latest['id']);self.assertEqual(obj.read_text(),'first');self.assertEqual(sum(x['latest'] for x in rows),1)
 def test_catalog_never_publishes_links_or_environment(self):
  c=Catalog(self.root,self.root/'store');self.addCleanup(c.db.close);p=self.root/'release';p.mkdir();(self.root/'secret').write_text('secret');f=p/'secret.txt';f.symlink_to(self.root/'secret');c.publish('a','job-000001',p,f);env=p/'.env';env.write_text('secret');c.publish('a','job-000001',p,env);self.assertEqual(c.artifacts('a','job-000001'),[])
 def test_catalog_validation_is_host_owned(self):
  w=self.w['root'];p=w/'workspace/deliverables/job-000001';p.mkdir(parents=True);(p/'result.json').write_text('{"status":"verified"}');(self.root/'roster.json').write_text(json.dumps({'workers':[{'id':'hermes-01','title':'Study'}]}));(self.root/'events.jsonl').write_text('');c=Catalog(self.root,self.root/'store');self.addCleanup(c.db.close);c.scan();self.assertEqual(c.tasks()[0]['validation_status'],'in_progress');(self.root/'events.jsonl').write_text(json.dumps({'kind':'case-accepted','worker':'hermes-01','task':'job-000001'})+'\n');c.scan();self.assertEqual(c.tasks()[0]['validation_status'],'verified')
if __name__=='__main__':unittest.main()
