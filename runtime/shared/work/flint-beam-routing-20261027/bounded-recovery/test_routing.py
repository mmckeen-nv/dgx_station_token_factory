import json, unittest, tempfile
from pathlib import Path
from unittest.mock import patch
import routing_policy as p
import routed_transport as r

class RoutingTests(unittest.TestCase):
 def setUp(self):
  r.latched.clear();r.recovery_holds.clear();r.active=0;r.reserved=0;r.cooldown_until=0
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);root_patch=patch.object(r,'ROOT',Path(self.tmp.name));root_patch.start();self.addCleanup(root_patch.stop)
  self.w={'id':'test','task':'case1'};self.data={'messages':[{'role':'user','content':'solve'}],'max_tokens':32768}
  self.cfg={'enabled':True,'workers':'*'}
 def test_native_tool_history(self):
  for name in ['terminal','bash','exec']:
   d={'messages':[{'role':'assistant','tool_calls':[{'id':'a','function':{'name':name,'arguments':'{"x":1}'}}]},{'role':'tool','tool_call_id':'a','content':'failed','is_error':True}]}
   m=p.normalize(d)['messages'];self.assertEqual(m[0]['content'][0]['name'],name);self.assertEqual(m[1]['content'][0]['tool_call_id'],'a');self.assertTrue(m[1]['content'][0]['is_error'])
 def test_long_context_is_beam(self):
  with patch.object(r,'choose',side_effect=AssertionError('must not call')):
   self.assertEqual(r.decision(self.w,self.data,30000,self.cfg),('beam','long-context'))
 def test_trusted_failure_latches_for_case(self):
  self.w['case_failures']=2;self.assertEqual(r.decision(self.w,self.data,100,self.cfg)[0],'beam')
  self.w['case_failures']=0;self.assertEqual(r.decision(self.w,self.data,100,self.cfg)[0],'beam')
  self.w['task']='case2'
  with patch.object(r,'choose',return_value={'target':'flint'}):self.assertEqual(r.decision(self.w,self.data,100,self.cfg)[0],'flint')
 def test_stream_tool_reassembly(self):
  chunks=[{'choices':[{'delta':{'tool_calls':[{'index':0,'id':'call1','function':{'name':'record','arguments':'{"x":'}}]}}]},{'choices':[{'delta':{'tool_calls':[{'index':0,'function':{'arguments':'1}'}}]},'finish_reason':'tool_calls'}]}]
  raw=b''.join(b'data: '+json.dumps(x).encode()+b'\n\n' for x in chunks)+b'data: [DONE]\n\n'
  msg,finish,_=r.parse(raw,True);self.assertEqual(finish,'tool_calls');self.assertEqual(json.loads(msg['tool_calls'][0]['function']['arguments']),{'x':1})
 def test_bad_or_cutoff_tools_rejected(self):
  self.assertFalse(r.valid_response({}, {'content':'x'},'length')[0])
  self.assertFalse(r.valid_response({}, {'tool_calls':[{'id':'a','function':{'name':'unknown','arguments':'{}'}}]},'tool_calls')[0])
  self.assertFalse(r.valid_response({'tool_choice':'required'},{'content':'done'},'stop')[0])
 def test_forced_tool_is_enforced(self):
  data={'tools':[{'type':'function','function':{'name':'a','parameters':{}}},{'type':'function','function':{'name':'b','parameters':{}}}],'tool_choice':{'type':'function','function':{'name':'a'}}}
  msg={'tool_calls':[{'id':'1','function':{'name':'b','arguments':'{}'}}]}
  self.assertFalse(r.valid_response(data,msg,'tool_calls')[0])
 def test_multimodal_does_not_route_to_flint(self):
  data={'messages':[{'role':'user','content':[{'type':'image_url','image_url':{'url':'data:test'}}]}]}
  with patch.object(r,'choose',side_effect=AssertionError('must not call')):self.assertEqual(r.decision(self.w,data,100,self.cfg)[1],'nontext-content')
 def test_busy_does_not_send_flint_completion(self):
  class H:
   def __enter__(self):return self
   def __exit__(self,*a):pass
   def read(self):return b'{"count":100}'
  r.active=4
  with patch.object(r,'config',return_value=self.cfg),patch.object(r,'choose',return_value={'target':'flint'}),patch.object(r.urllib.request,'urlopen',return_value=H()) as url,patch.object(r,'beam_open',return_value='beam') as beam:
   self.assertEqual(r.open_request(self.w,self.data,100),'beam');self.assertEqual(url.call_count,1);self.assertEqual(beam.call_args.args[2],'flint-busy-spillover')
  self.assertEqual(r.active,4);self.assertEqual(r.reserved,0)
 def test_fallback_keeps_original_budget_and_releases_slot(self):
  class H:
   def __init__(self,raw):self.raw=raw
   def __enter__(self):return self
   def __exit__(self,*a):pass
   def read(self):return self.raw
  values=[H(b'{"count":100}'),H(b'{"choices":[{"message":{"content":"partial"},"finish_reason":"length"}]}')]
  with patch.object(r,'config',return_value=self.cfg),patch.object(r,'choose',return_value={'target':'flint'}),patch.object(r.urllib.request,'urlopen',side_effect=values),patch.object(r,'beam_open',return_value='beam') as beam:
   self.assertEqual(r.open_request(self.w,self.data,100),'beam');self.assertEqual(beam.call_args.args[1]['max_tokens'],32768)
  self.assertEqual(r.active,0);self.assertEqual(r.reserved,0)
 def test_beam_error_propagates_once(self):
  with patch.object(r,'config',return_value={'enabled':False}),patch.object(r,'beam_open',side_effect=RuntimeError('beam')) as beam:
   with self.assertRaises(RuntimeError):r.open_request(self.w,self.data,100)
   self.assertEqual(beam.call_count,1)
 def test_128k_budget_preserves_32k_output_and_template_margin(self):
  class H:
   def __init__(self,raw):self.raw=raw
   def __enter__(self):return self
   def __exit__(self,*a):pass
   def read(self):return self.raw
  cfg={**self.cfg,'flint_context_limit':131072,'flint_output_tokens':32768,'flint_token_budget':163840,'flint_template_safety_tokens':256}
  for count,expected in [(98048,'flint'),(98049,'beam')]:
   hs=[H(json.dumps({'count':count}).encode()),H(b'{"choices":[{"message":{"content":"done"},"finish_reason":"stop"}]}')]
   with patch.object(r,'config',return_value=cfg),patch.object(r,'choose',return_value={'target':'flint'}),patch.object(r.urllib.request,'urlopen',side_effect=hs) as url,patch.object(r,'beam_open',return_value='beam'),patch.object(r,'log'):
    out=r.open_request(self.w,self.data,98000)
    if expected=='flint':
     self.assertEqual(out.selected_model,r.FLINT);self.assertEqual(json.loads(url.call_args.args[0].data)['max_tokens'],32768)
    else:self.assertEqual(out,'beam')
   self.assertEqual(r.active,0);self.assertEqual(r.reserved,0)
 def test_recovery_returns_to_flint_after_two_held_requests(self):
  with patch.object(r,'choose',side_effect=[{'target':'beam','evidence':{'source':'dimensions'}},{'target':'flint'}]) as choose:
   self.assertEqual(r.decision(self.w,self.data,100,self.cfg),('beam','switchyard-recovery'))
   for i in range(2):self.assertEqual(r.decision(self.w,self.data,100,self.cfg),('beam','switchyard-recovery-hold'))
   self.assertEqual(r.decision(self.w,self.data,100,self.cfg)[0],'flint');self.assertEqual(choose.call_count,2)
 def test_unresolved_recovery_signal_stays_beam(self):
  with patch.object(r,'choose',return_value={'target':'beam'}) as choose:
   for i in range(7):self.assertEqual(r.decision(self.w,self.data,100,self.cfg)[0],'beam')
   self.assertEqual(choose.call_count,3)
 def test_invalid_output_remains_hard_pinned(self):
  r.latch(self.w,'invalid-tool-or-json:JSONDecodeError')
  with patch.object(r,'choose',side_effect=AssertionError('Must retain safety escalation')):
   for i in range(10):self.assertEqual(r.decision(self.w,self.data,100,self.cfg)[0],'beam')
 def test_new_task_does_not_inherit_recovery_hold(self):
  with patch.object(r,'choose',side_effect=[{'target':'beam'},{'target':'flint'}]):
   self.assertEqual(r.decision(self.w,self.data,100,self.cfg)[0],'beam');self.w['task']='new-task';self.assertEqual(r.decision(self.w,self.data,100,self.cfg)[0],'flint')
if __name__=='__main__':unittest.main()
