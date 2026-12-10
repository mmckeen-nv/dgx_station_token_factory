import hashlib,json,pathlib,tempfile,unittest
import seal_release as m
class Sealing(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.root=pathlib.Path(self.t.name);self.old=(m.TOOLS,m.JOBS_ROOT);m.TOOLS=self.root/'tools';m.JOBS_ROOT=self.root/'jobs';self.job=m.JOBS_ROOT/'job-999999';self.job.mkdir(parents=True);(self.job/'raw').mkdir();(self.job/'src').mkdir();v=m.TOOLS/'viewer';(v/'vendor').mkdir(parents=True)
  for name in ['index.html','city-lab.css','city-viewer.js','sha256.js','vendor/lib.js']:(v/name).write_text('maintained '+name)
  self.put('city.json',{'id':'test'});self.put('config.json',{'a':1});self.put('src/study.py','import json\nx=json.load(open("raw/a.json"))\nprint(x)')
  for role in ['a','b']:self.put('raw/'+role+'.json',{'input_hashes':{'city_file_sha256':m.digest(self.job/'city.json'),'config_file_sha256':m.digest(self.job/'config.json')}})
  self.exp={'worker':'opencode-05','task':self.job.name,'question':'worker question','substantive_change':'worker change','assumptions':['assumed'],'limitations':['limited'],'city':'city.json','baseline':'raw/a.json','candidate':'raw/b.json'};self.put('experiment.json',self.exp)
 def tearDown(self):m.TOOLS,m.JOBS_ROOT=self.old;self.t.cleanup()
 def put(self,n,d):(self.job/n).write_text(d if isinstance(d,str) else json.dumps(d))
 def test_preserves_research_binds_exact_bytes(self):
  hashes={n:m.digest(self.job/n) for n in ['city.json','config.json','src/study.py','raw/a.json','raw/b.json']};r=m.seal(self.job);e=json.loads((self.job/'experiment.json').read_text());self.assertEqual(r['configs'],{'baseline':'config.json','candidate':'config.json'});self.assertEqual(e['question'],self.exp['question']);self.assertEqual(hashes,{n:m.digest(self.job/n) for n in hashes});manifest=json.loads((self.job/'artifact-manifest.json').read_text());self.assertTrue(all(m.digest(self.job/x['path'])==x['sha256'] for x in manifest['artifacts']))
 def test_missing_exact_config_rejected_before_viewer(self):
  self.put('config.json',{'a':2})
  with self.assertRaisesRegex(ValueError,'Exact executed config'):m.seal(self.job)
  self.assertFalse((self.job/'index.html').exists())
 def test_city_mismatch(self):
  self.put('city.json',{'id':'changed'})
  with self.assertRaisesRegex(ValueError,'city hash'):m.seal(self.job)
 def test_missing_worker_source(self):
  (self.job/'src/study.py').unlink()
  with self.assertRaisesRegex(ValueError,'actual editable'):m.seal(self.job)
 def test_no_worker_analysis_created(self):m.seal(self.job);self.assertFalse((self.job/'analysis.json').exists())
 def test_path_escape(self):
  self.exp['city']='../city.json';self.put('experiment.json',self.exp)
  with self.assertRaisesRegex(ValueError,'Unsafe'):m.seal(self.job)
 def test_missing_csv_header_only_format_is_added(self):
  value='actual,3,0,0,count,raw/a.json\n';self.put('checks.csv',value);m.seal(self.job);self.assertEqual((self.job/'checks.csv').read_text(),'name,observed,reference,atol,units,source\n'+value)
 def test_existing_csv_header_unchanged(self):
  value='name,observed,reference,atol,units,source\nactual,3,0,0,count,raw/a.json\n';self.put('checks.csv',value);m.seal(self.job);self.assertEqual((self.job/'checks.csv').read_text(),value)
 def test_malformed_csv_is_not_repaired(self):
  self.put('checks.csv','actual,madeup,0,0,count,raw/a.json\n')
  with self.assertRaisesRegex(ValueError,'malformed numerical'):m.seal(self.job)
 def test_symlink_parent(self):
  target=self.root/'foreign';target.mkdir();(target/'evil.py').write_text('bad');(self.job/'src/link').symlink_to(target,target_is_directory=True)
  with self.assertRaisesRegex(ValueError,'escaped'):m.safe(self.job,'src/link/evil.py')
if __name__=='__main__':unittest.main()
