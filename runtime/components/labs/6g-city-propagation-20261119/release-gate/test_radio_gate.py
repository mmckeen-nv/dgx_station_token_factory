"""Synthetic interface fixtures only; never worker results or physics evidence."""
import copy,hashlib,json,math,pathlib,tempfile,unittest
from PIL import Image
from radio_release_gate import check,compare,run,GateError

def put(root,name,obj):
 p=root/name;p.parent.mkdir(exist_ok=True,parents=True);p.write_text(json.dumps(obj));return hashlib.sha256(p.read_bytes()).hexdigest()
def fixture(root):
 city={'geometry_revision':'source-vertical-occupancy-v2','ground':{'z_m':0}};cs=put(root,'city.json',city);refs={}
 for role,samples,txz,gain in [('baseline',100,10,1e-8),('candidate',100,11,2e-8),('refined',200,10,1e-8)]:
  tx={'id':'tx','position_m':[0,0,txz],'power_dbm':0};rxs=[{'id':str(i),'position_m':[10+5*i,0,1.5]} for i in range(3)]
  settings={'max_depth':2,'samples_per_src':samples,'max_num_paths_per_src':5000,'seed':1,'specular_reflection':True,'refraction':True,'diffraction':True};cfg={'transmitters':[tx],'receivers':rxs,'frequency_hz':28e9,'solver':settings};ch=put(root,role+'.config.json',cfg)
  result={'run_id':'test-only-'+role,'geometry_revision':city['geometry_revision'],'frequency_hz':28e9,'transmitters':[tx],'input_hashes':{'city_file_sha256':cs,'config_file_sha256':ch},'solver':{**settings,'backend':'llvm_ad_mono_polarized','threads':4,'geometry_version':2,'path_count':3,'candidate_generation':{'method':'stored-candidate-slots-v2','per_transmitter':[{'capacity_reached':False}]}},'visualization':{'is_subset':False},'receivers':[]}
  for rx in rxs:
   ray={'vertices_m':[tx['position_m'],rx['position_m']],'interaction_types':[],'tx_id':'tx','power_gain_linear':gain,'loss_db':-10*math.log10(gain),'delay_s':math.dist(tx['position_m'],rx['position_m'])/299792458}
   result['receivers'].append({**rx,'received_power_dbm':10*math.log10(gain),'links':[{'tx_id':'tx','path_count':1,'power_gain_linear':gain,'received_power_dbm':10*math.log10(gain)}],'paths':[ray]})
  rh=put(root,'raw/'+role+'.json',result);refs[role]=(result,rh)
 exp={'worker':'opencode-05','task':root.name,'city':'city.json','baseline':'raw/baseline.json','candidate':'raw/candidate.json','configs':{'baseline':'baseline.config.json','candidate':'candidate.config.json'}};put(root,'experiment.json',exp)
 a=run(root,exp['baseline'],exp['configs']['baseline'],'city.json');b=run(root,exp['candidate'],exp['configs']['candidate'],'city.json');c=run(root,'raw/refined.json','refined.config.json','city.json')
 facts=compare(a,b);analysis={**facts,**{role+'_'+k:r[k] for role,r in [('baseline',a),('candidate',b)] for k in ['receiver_count','receivers_with_paths','computed_paths','min_rx_agl_m','max_rx_agl_m']},'status':'inconclusive','convergence':[{**compare(a,c),'branch':'baseline','runs':[{'result':'raw/baseline.json','config':'baseline.config.json'},{'result':'raw/refined.json','config':'refined.config.json'}],'status':'inconclusive','limitations':'Synthetic interface test fixture; no real city conclusions.'}]};analysis['source']='src/analysis.py';source=root/'src/analysis.py';source.parent.mkdir();source.write_text("import json\ndef inspect(path):\n    data=json.loads(path.read_text())\n    return [r['received_power_dbm'] for r in data['receivers']]\n");exp['sources']=[{'path':'src/analysis.py','sha256':hashlib.sha256(source.read_bytes()).hexdigest()}];put(root,'experiment.json',exp);put(root,'analysis.json',analysis)
 image=Image.new('RGB',(400,300));image.putdata([(x%256,y%256,(x+y)%256) for y in range(300) for x in range(400)]);image.save(root/'preview.png');previewsha=hashlib.sha256((root/'preview.png').read_bytes()).hexdigest()
 put(root,'preview.render.json',{'renderer':'Mitsuba CPU optical scene renderer','backend':'llvm_ad_rgb','geometry_revision':city['geometry_revision'],'city_sha256':cs,'png_sha256':previewsha,'resolution':[400,300],'source_results':[{'run_id':refs[k][0]['run_id'],'sha256':refs[k][1]} for k in ['baseline','candidate']]})
 (root/'run.log').write_text('\n'.join(r[0]['run_id'] for r in refs.values()));put(root,'execution.json',{'logs':['run.log'],'commands':['test fixture only']})
class RadioGateTests(unittest.TestCase):
 def setUp(self):self.temp=tempfile.TemporaryDirectory();self.root=pathlib.Path(self.temp.name)/'job-000001';self.root.mkdir();fixture(self.root)
 def tearDown(self):self.temp.cleanup()
 def test_consistent_inconclusive_fixture_passes(self):self.assertEqual(check(self.root)['status'],'inconclusive')
 def test_blank_image_even_with_matching_hash_fails(self):
  Image.new('RGB',(400,300),'blue').save(self.root/'preview.png');r=json.loads((self.root/'preview.render.json').read_text());r['png_sha256']=hashlib.sha256((self.root/'preview.png').read_bytes()).hexdigest();put(self.root,'preview.render.json',r)
  with self.assertRaisesRegex(GateError,'blank'):check(self.root)
 def test_false_claim_fails(self):
  a=json.loads((self.root/'analysis.json').read_text());a['candidate_computed_paths']=100000;put(self.root,'analysis.json',a)
  with self.assertRaisesRegex(GateError,'claim disagrees'):check(self.root)
 def test_stale_config_fails(self):
  c=json.loads((self.root/'candidate.config.json').read_text());c['frequency_hz']=3.5e9;put(self.root,'candidate.config.json',c)
  with self.assertRaisesRegex(GateError,'config hash'):check(self.root)
 def test_no_convergence_run_fails(self):
  a=json.loads((self.root/'analysis.json').read_text());a['convergence'][0]['runs']=[];put(self.root,'analysis.json',a)
  with self.assertRaisesRegex(GateError,'two actual'):check(self.root)
 def test_old_candidate_diagnostic_fails(self):
  r=json.loads((self.root/'raw/baseline.json').read_text());r['solver']['candidate_generation'].pop('method');put(self.root,'raw/baseline.json',r)
  with self.assertRaisesRegex(GateError,'corrected actual'):check(self.root)
 def test_missing_real_execution_log_fails(self):
  (self.root/'run.log').write_text('placeholder')
  with self.assertRaisesRegex(GateError,'stdout run IDs'):check(self.root)
 def test_false_supported_conclusion_fails(self):
  a=json.loads((self.root/'analysis.json').read_text());a['status']='supported';put(self.root,'analysis.json',a)
  with self.assertRaisesRegex(GateError,'Supported comparison'):check(self.root)
 def test_broken_ray_delay_fails(self):
  r=json.loads((self.root/'raw/baseline.json').read_text());r['receivers'][0]['paths'][0]['delay_s']=1;put(self.root,'raw/baseline.json',r)
  with self.assertRaisesRegex(GateError,'delay/length'):check(self.root)
 def test_unrelated_primary_convergence_cannot_support_claim(self):
  a=json.loads((self.root/'analysis.json').read_text());a['convergence'][0]['branch']='candidate';put(self.root,'analysis.json',a)
  with self.assertRaisesRegex(GateError,'primary physical inputs'):check(self.root)
 def test_print_only_source_fails_even_with_matching_hash(self):
  source=self.root/'src/analysis.py';source.write_text("print('done')\n");e=json.loads((self.root/'experiment.json').read_text());e['sources'][0]['sha256']=hashlib.sha256(source.read_bytes()).hexdigest();put(self.root,'experiment.json',e)
  with self.assertRaisesRegex(GateError,'placeholder'):check(self.root)
 def test_default_antenna_patterns_are_equivalent(self):
  c=json.loads((self.root/'refined.config.json').read_text());c['tx_pattern']='iso';h=put(self.root,'refined.config.json',c);r=json.loads((self.root/'raw/refined.json').read_text());r['input_hashes']['config_file_sha256']=h;put(self.root,'raw/refined.json',r);self.assertEqual(check(self.root)['status'],'inconclusive')
 def test_oversized_pixel_header_fails_before_decode(self):
  import struct,zlib
  p=self.root/'preview.png';data=bytearray(p.read_bytes());data[16:24]=struct.pack('>II',5000,5000);data[29:33]=struct.pack('>I',zlib.crc32(data[12:29])&0xffffffff);p.write_bytes(data)
  r=json.loads((self.root/'preview.render.json').read_text());r['resolution']=[5000,5000];r['png_sha256']=hashlib.sha256(data).hexdigest();put(self.root,'preview.render.json',r)
  with self.assertRaisesRegex(GateError,'pixel bound'):check(self.root)
if __name__=='__main__':unittest.main()
