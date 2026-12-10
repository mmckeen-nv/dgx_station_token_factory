import json,pathlib,tempfile,unittest
from fleet_metrics import Ledger,FLINT,BEAM
class MetricsTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=pathlib.Path(self.tmp.name);self.l=Ledger(self.root/'db.sqlite');self.addCleanup(self.l.db.close)
 def rows(self,source,rows):
  p=self.root/(source+'.jsonl')
  with p.open('a') as f:
   for r in rows:f.write(json.dumps({'worker':'a','task':'job-1',**r})+'\n')
  self.l.ingest(p,source)
 def result(self):return self.l.snapshot([{'id':'a'},{'id':'idle'}],now=200)
 def request(self,at,m):return {'finished_at':at,'selected_model':m,'ok':True}
 def test_mixed_model_validation_credits_actual_completing_model(self):
  self.rows('requests',[self.request(10,FLINT),self.request(15,BEAM)])
  self.rows('events',[{'at':12,'kind':'private-user-repair-request','error':'Wrong source'},{'at':16,'kind':'case-accepted'}])
  d=self.result();self.assertEqual(d['by_model'][FLINT]['error_count'],1);self.assertEqual(d['by_model'][BEAM]['task_complete_count'],1);self.assertEqual(d['totals']['output_quality_pct'],50)
 def test_unknown_is_not_attributed_to_later_model(self):
  self.rows('requests',[self.request(20,FLINT)]);self.rows('events',[{'at':10,'kind':'case-accepted'}]);d=self.result();self.assertEqual(d['by_model']['unknown']['task_complete_count'],1);self.assertEqual(d['coverage']['outcomes_without_model_identity'],1)
 def test_legacy_untimestamped_requests_are_unknown_not_guessed(self):
  self.rows('requests',[{'ok':True,'usage':{}}]);self.rows('events',[{'at':10,'kind':'case-accepted'}]);d=self.result();self.assertEqual(d['coverage']['requests_without_timestamp'],1);self.assertEqual(d['by_model']['unknown']['task_complete_count'],1)
 def test_no_grade_without_evidence(self):self.assertIsNone(self.result()['by_agent']['idle']['counters']['output_quality_pct'])
 def test_budget_and_infrastructure_are_not_mistakes(self):
  self.rows('events',[{'at':10,'kind':'turn-budget-checkpoint'},{'at':11,'kind':'private-user-repair-request','error':'No such file or directory'},{'at':12,'kind':'private-user-budget-continuation'},{'at':13,'kind':'worker-failure'}]);d=self.result()['totals'];self.assertEqual(d['error_count'],0);self.assertIsNone(d['output_quality_pct']);self.assertEqual(d['infrastructure_error_count'],1);self.assertEqual(d['budget_continuation_count'],1)
 def test_escalation_excludes_hold_capacity_and_context(self):
  self.rows('routing',[{'at':10+i,'selected_model':BEAM,'reason':reason} for i,reason in enumerate(['switchyard-recovery','switchyard-recovery-hold','flint-busy-spillover','long-context','independent-check-failures','latched:independent-check-failures'])]);d=self.result();self.assertEqual(d['by_model'][FLINT]['escalation_count'],2);self.assertEqual(d['by_model'][BEAM]['escalation_received_count'],2)
 def test_malformed_response_and_transport_distinction(self):
  self.rows('routing',[{'at':10,'reason':'flint-response-escalation:invalid-tool-or-json:ValueError','selected_model':BEAM},{'at':11,'reason':'stream-failure:TimeoutError','selected_model':FLINT}]);self.rows('requests',[{'finished_at':11,'ok':False,'selected_model':FLINT}]);d=self.result()['totals'];self.assertEqual(d['error_count'],1);self.assertEqual(d['malformed_response_count'],1);self.assertEqual(d['transport_error_count'],1);self.assertIsNone(d['output_quality_pct'])
 def test_completed_tasks_are_unique_and_ingest_idempotent(self):
  self.rows('events',[{'at':10,'kind':'case-accepted'},{'at':11,'kind':'case-accepted'}]);self.l.ingest(self.root/'events.jsonl','events');self.assertEqual(self.result()['totals']['task_complete_count'],1)
 def test_partial_append_and_restart_preserve_offsets(self):
  p=self.root/'events.jsonl';r=json.dumps({'at':10,'worker':'a','task':'job-1','kind':'case-accepted'});p.write_text(r[:20]);self.l.ingest(p,'events');self.assertEqual(self.result()['totals']['task_complete_count'],0)
  with p.open('a') as f:f.write(r[20:]+'\n')
  self.l.ingest(p,'events');other=Ledger(self.root/'db.sqlite');self.addCleanup(other.db.close);other.ingest(p,'events');self.assertEqual(other.snapshot([],now=200)['totals']['task_complete_count'],1)
 def test_log_replacement_does_not_duplicate_events(self):
  self.rows('events',[{'at':10,'kind':'case-accepted'}]);p=self.root/'events.jsonl';copy=self.root/'new';copy.write_text(p.read_text());copy.replace(p);self.l.ingest(p,'events');self.assertEqual(self.result()['totals']['validation_pass_count'],1)
 def test_model_agent_and_total_reconcile(self):
  self.rows('requests',[self.request(10,FLINT)]);self.rows('events',[{'at':11,'kind':'case-accepted'},{'at':12,'kind':'private-user-repair-request','error':'Wrong answer'}]);d=self.result()
  for key in ('task_complete_count','error_count','validation_pass_count','validation_fail_count','model_request_count'):
   self.assertEqual(d['totals'][key],sum(x[key] for x in d['by_model'].values()));self.assertEqual(d['totals'][key],sum(x['counters'][key] for x in d['by_agent'].values()))
if __name__=='__main__':unittest.main()
