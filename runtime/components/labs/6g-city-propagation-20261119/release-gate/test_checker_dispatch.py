"""Dispatcher transparency tests; no installed interpreter replacement required."""
import hashlib,json,os,pathlib,signal,subprocess,sys,tempfile,time,unittest
import checker_dispatch as module
from test_radio_gate import fixture
DIR=pathlib.Path(__file__).parent.resolve()
REAL=os.environ.get('RADIO_TEST_REAL',sys.executable)
ORIGINAL=sys.executable

def launch(args,stdin=None,force=False,root=None):
 code=f"import sys,pathlib;sys.path.insert(0,{str(DIR)!r});import checker_dispatch as d;d.REAL={REAL!r};d.ORIGINAL={ORIGINAL!r};d.ROOT=pathlib.Path({str(DIR)!r});d.FEEDBACK_PATH=pathlib.Path({str((root or DIR)/'test-feedback.json')!r});"
 if force:code+='d.candidate=lambda *x: True;'
 code+=f'sys.argv=["dispatcher",*{args!r}];raise SystemExit(d.main())'
 return subprocess.Popen([sys.executable,'-c',code],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,cwd=root,text=False)
class DispatchTests(unittest.TestCase):
 def test_narrow_eligibility(self):
  env={'OMP_NUM_THREADS':'2','OPENBLAS_NUM_THREADS':'2'}
  self.assertTrue(module.candidate(['-'],env,'/workspace/deliverables/job-000123'))
  self.assertFalse(module.candidate(['-c','pass'],env,'/workspace/deliverables/job-000123'))
  self.assertFalse(module.candidate(['-'],{},'/workspace/deliverables/job-000123'))
  self.assertFalse(module.candidate(['-'],env,'/workspace'))
 def test_ordinary_args_prefix_argv_env_and_exit(self):
  code='import os,sys,json;print(json.dumps([sys.prefix,sys.executable,sys.argv,os.environ.get("OMP_NUM_THREADS")]))'
  args=['-c',code,'literal-$()'];expected=subprocess.run([ORIGINAL,*args],capture_output=True).stdout
  p=launch(args);out,err=p.communicate(timeout=5);self.assertEqual(p.returncode,0);self.assertEqual(out,expected)
  p=launch(['-c','raise SystemExit(23)']);p.communicate(timeout=5);self.assertEqual(p.returncode,23)
 def test_mismatching_stdin_is_unchanged(self):
  data=b'import sys;print(sys.prefix);print(sys.executable);print("UNCHANGED")\n';expected=subprocess.run([ORIGINAL,'-'],input=data,capture_output=True).stdout
  p=launch(['-'],force=True);out,err=p.communicate(data,timeout=5);self.assertEqual(p.returncode,0);self.assertEqual(out,expected)
 def test_large_stdin_stream_is_preserved(self):
  data=b'#'+b'x'*100000+b'\nprint("large-source-preserved")\n';p=launch(['-'],force=True);out,err=p.communicate(data,timeout=5);self.assertEqual(p.returncode,0);self.assertEqual(out,b'large-source-preserved\n')
 def test_host_script_hash_is_exact(self):
  data=(DIR/'trusted-host-script.txt').read_bytes();self.assertEqual(hashlib.sha256(data).hexdigest(),module.TRUSTED_SCRIPT_SHA);self.assertNotEqual(hashlib.sha256(data+b'\n').hexdigest(),module.TRUSTED_SCRIPT_SHA)
 def test_exact_host_script_enters_independent_gate(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=pathlib.Path(tmp)/'job-000001';root.mkdir();fixture(root);(root/'tests').mkdir();(root/'tests/test_research.py').write_text('import unittest\nclass T(unittest.TestCase):\n def test_a(self):self.assertTrue(True)\n def test_b(self):self.assertTrue(True)\n def test_c(self):self.assertTrue(True)\n')
   p=launch(['-'],force=True,root=root);out,err=p.communicate((DIR/'trusted-host-script.txt').read_bytes(),timeout=5);self.assertEqual(p.returncode,0,err);self.assertTrue(json.loads((root/'test-feedback.json').read_text())['passed']);self.assertIn(b'RESEARCH_TEST_RECEIPT:',out)
 def test_gate_failure_does_not_execute_host_tests(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=pathlib.Path(tmp)/'job-000001';root.mkdir();p=launch(['-'],force=True,root=root);out,err=p.communicate((DIR/'trusted-host-script.txt').read_bytes(),timeout=5);self.assertEqual(p.returncode,1);self.assertIn(b'RADIO_GATE_FAILED:',err);self.assertFalse(json.loads((root/'test-feedback.json').read_text())['passed']);self.assertNotIn(b'RESEARCH_TEST_RECEIPT:',out)
 def test_sigterm_propagates_and_reaps_child(self):
  p=launch(['-'],force=True);p.stdin.write(b'import os,time;print(os.getpid(),flush=True);time.sleep(30)\n');p.stdin.close();child=int(p.stdout.readline());p.send_signal(signal.SIGTERM);p.wait(timeout=5);self.assertEqual(p.returncode,-signal.SIGTERM)
  with self.assertRaises(ProcessLookupError):os.kill(child,0)
  p.stdout.close();p.stderr.close()
if __name__=='__main__':unittest.main()
