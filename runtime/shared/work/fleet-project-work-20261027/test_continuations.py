import importlib.util,json,os,tempfile,threading,unittest,urllib.error,urllib.request
from pathlib import Path
from unittest.mock import patch,Mock
import continuation_control as c
import sys
sys.path.append('__DGX_LINUX_HOME__/work/autonomous-fleet-20261027')
spec=importlib.util.spec_from_file_location('candidate_supervisor',Path(__file__).with_name('supervisor.py'));s=importlib.util.module_from_spec(spec);spec.loader.exec_module(s)
class ContinuationTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
  self.stack=[]
  for obj,key,value in [(s,'ROOT',self.root),(s,'stop',threading.Event()),(s,'db',None)]:
   p=patch.object(obj,key,value);p.start();self.addCleanup(p.stop)
 def worker(self):
  r=self.root/'worker';(r/'workspace').mkdir(parents=True);(r/'logs').mkdir();return {'id':'test-worker','root':r,'runtime':'hermes','project':'scheduler','title':'Checked scheduling case','container':'owned-test','key':'test-only','port':12345,'task':'job-000000','sequence':0,'accepted':0,'turns':0,'turn_calls':0,'model_calls':0,'requests':0,'active_requests':0,'heartbeats':0,'progress':0,'session':'preserved-session','case_failures':0,'budget_continuations':0,'budget_checkpoints':0}
 def test_fingerprint_ignores_touch_old_cases_and_bookkeeping(self):
  w=self.worker();p=w['root']/'workspace/deliverables/job-000000';p.mkdir(parents=True);(p/'evidence.json').write_text('{"value":1}')
  before=c.fingerprint(w['root']/'workspace',w['task']);os.utime(p/'evidence.json',None);(p/'progress.json').write_text('{"timestamp":1}');old=p.parent/'job-old';old.mkdir();(old/'result.json').write_text('old')
  self.assertEqual(before['hash'],c.fingerprint(w['root']/'workspace',w['task'])['hash']);(p/'evidence.json').write_text('{"value":2}');self.assertNotEqual(before['hash'],c.fingerprint(w['root']/'workspace',w['task'])['hash'])
 def test_no_cancellation_with_inflight_request(self):
  with patch.object(c,'abort_native') as abort:
   with self.assertRaises(RuntimeError):c.stop_budget_turn({'requests':1},None,None,[],None)
   abort.assert_not_called()
 def test_host_pid_namespace_is_never_signalled(self):
  d={'Config':{'Labels':{'swarm.autonomous.owner':c.OWNER}},'HostConfig':{'PidMode':'host'}}
  with patch.object(c.subprocess,'check_output',return_value=json.dumps([d])),patch.object(c.subprocess,'run') as run:
   with self.assertRaises(AssertionError):c.signal_turn({'turn_token':'x'*32,'container':'owned-test'},0)
   run.assert_not_called()
 def test_native_claw_abort_resolves_session_and_waits(self):
  w={'runtime':'openclaw','session':'session-id'}
  with patch.object(c,'_claw',side_effect=[{'ok':True,'key':'agent:main:explicit:session-id'},{'ok':True,'runIds':['owned-run']},{'status':'error'}]) as rpc:
   c.abort_native(w,[],'claw');self.assertEqual([x.args[1] for x in rpc.call_args_list],['sessions.resolve','chat.abort','agent.wait']);self.assertEqual(rpc.call_args_list[1].args[2]['sessionKey'],'agent:main:explicit:session-id')
 def test_opencode_waits_for_idle(self):
  with patch.object(c,'_http',side_effect=[True,{'s':{'type':'busy'}},{'s':{'type':'idle'}}]) as http,patch.object(c.time,'sleep'):
   c.abort_native({'runtime':'opencode','session':'s'},[],'claw');self.assertEqual(http.call_count,3)
 def test_missing_output_at_budget_is_checkpoint_not_quality_failure(self):
  self.assertTrue(c.incomplete(FileNotFoundError('missing result')));self.assertFalse(c.incomplete(ValueError('wrong numerical evidence')))
 def test_budget_rejection_is_deduplicated(self):
  w=self.worker();w['turn_calls']=24;s.workers.clear();s.workers[w['id']]=w
  server=s.http.server.ThreadingHTTPServer(('__DGX_LOOPBACK__',0),s.Proxy);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
  try:
   with patch.object(s,'event') as event:
    for i in range(2):
     req=urllib.request.Request(f'http://__DGX_LOOPBACK__:{server.server_port}/v1/chat/completions',b'{}',headers={'Authorization':'Bearer test-only'})
     with self.assertRaises(urllib.error.HTTPError) as error:urllib.request.urlopen(req)
     self.assertEqual(error.exception.code,409)
    self.assertEqual(w['budget_checkpoints'],1);self.assertEqual(event.call_count,1)
  finally:server.shutdown();server.server_close()
 def test_budget_cancels_only_turn_and_keeps_container(self):
  w=self.worker();p=Mock();p.returncode=None;p.poll.side_effect=lambda:p.returncode
  def launch(*a,**kw):w['budget_exhausted_at']=1;w['turn_calls']=24;return p
  def checkpoint(*a,**kw):p.returncode=0;return True
  with patch.object(s,'invocation',return_value=[]),patch.object(s,'event'),patch.object(s.subprocess,'Popen',side_effect=launch) as launch_mock,patch.object(s,'stop_budget_turn',side_effect=checkpoint) as checkpoint_mock,patch.object(s,'halt') as halt:
   s.one_turn(w,w['task'],'continue');self.assertTrue(w['turn_checkpointed']);checkpoint_mock.assert_called_once();halt.assert_not_called();self.assertIn('--env',launch_mock.call_args.args[0]);self.assertTrue(any(x.startswith('SWARM_TURN_ID=') for x in launch_mock.call_args.args[0]))
 def run_supervisor(self,stagnant_turns):
  w=self.worker();calls=[];events=[]
  def turn(worker,task,prompt):
   calls.append((task,prompt,worker.get('session'),worker.get('case_failures',0)));worker['turn_calls']=24;worker['turn_checkpointed']=len(calls)<=stagnant_turns;return False,'budget checkpoint'
  def validate(*a):
   if len(calls)<=stagnant_turns:raise FileNotFoundError('result.json is incomplete')
   s.stop.set();return {'case_verified':True}
  with patch.object(s,'setup'),patch.object(s,'halt'),patch.object(s,'remember'),patch.object(s,'human_delay',return_value=0),patch.object(s,'make',return_value={'instruction':'Write checked evidence'}),patch.object(s,'one_turn',side_effect=turn),patch.object(s,'validate',side_effect=validate),patch.object(s,'event',side_effect=lambda worker,kind,**kw:events.append((kind,kw))),patch.object(s.random.SystemRandom,'uniform',return_value=0):
   s.supervise(w)
  return w,calls,events
 def test_continuation_reuses_task_session_and_does_not_false_fail(self):
  w,calls,events=self.run_supervisor(1);self.assertEqual([x[0] for x in calls],['job-000000','job-000000']);self.assertEqual(calls[1][2],'preserved-session');self.assertEqual(calls[1][3],0);self.assertIn('BUDGET CONTINUATION',calls[1][1]);self.assertEqual(w['accepted'],1);self.assertEqual(w['budget_continuations'],1);self.assertFalse(any(x[0]=='private-user-repair-request' for x in events))
 def test_two_stagnant_checkpoints_trigger_different_diagnosis(self):
  w,calls,events=self.run_supervisor(2);self.assertEqual(calls[2][3],2);self.assertIn('different method',calls[2][1]);self.assertTrue(any(x[0]=='stagnant-budget-diagnosis' for x in events));self.assertEqual(w['accepted'],1)
if __name__=='__main__':unittest.main()
