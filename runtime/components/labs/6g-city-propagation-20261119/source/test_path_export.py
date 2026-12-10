"""No solver required: verify display selection cannot alter scientific aggregates."""
import math, unittest
import numpy as np
from path_export import balanced_quotas, export_paths

class PathExportChecks(unittest.TestCase):
 def fixture(self,budget):
  cfg={'transmitters':[{'id':'a','position_m':[0,0,0],'power_dbm':0},{'id':'b','position_m':[0,1,0],'power_dbm':20}], 'receivers':[{'id':'r0','position_m':[3,0,0]},{'id':'r1','position_m':[3,1,0]}], 'visualization':{'max_paths_total':budget}}
  ar=np.array([[[1,2,3],[.5,.4,.3]],[[1,0,0],[0,0,0]]],float);ai=np.zeros_like(ar);valid=ar>0;tau=np.ones_like(ar)*1e-8
  vertices=np.zeros((2,2,2,3,3));kinds=np.zeros((2,2,2,3),int);kinds[0,0,0,1]=1;kinds[:,0,0,2]=1
  return cfg,ar,ai,valid,tau,vertices,kinds
 def test_quota_budget_and_fairness(self):
  self.assertEqual(balanced_quotas([9,1,9],8),[4,1,3]);self.assertEqual(balanced_quotas([0,2],10),[0,2]);self.assertEqual(balanced_quotas([],10),[])
 def test_subsetting_preserves_counts_and_powers(self):
  full=export_paths(*self.fixture(20));small=export_paths(*self.fixture(3))
  self.assertEqual(small[1]['computed_path_count'],7);self.assertEqual(small[1]['exported_path_count'],3);self.assertTrue(small[1]['is_subset'])
  for f,s in zip(full[0],small[0]):self.assertEqual(f['links'],s['links']);self.assertEqual(f['received_power_dbm'],s['received_power_dbm'])
  self.assertEqual(small[0][0]['exported_path_count'],2);self.assertEqual(small[0][1]['exported_path_count'],1)
  self.assertAlmostEqual(small[0][0]['links'][0]['power_gain_linear'],14)
 def test_selection_uses_actual_transmitter_power_and_is_repeatable(self):
  a=export_paths(*self.fixture(3));b=export_paths(*self.fixture(3));self.assertEqual(a,b)
  self.assertEqual([p['tx_id'] for p in a[0][0]['paths']],['b','b'])
 def test_histograms_use_all_paths_not_subset(self):
  r=export_paths(*self.fixture(1));self.assertEqual(r[2],{'0':5,'1':1,'2':1});self.assertEqual(r[3],{'reflection':3})
 def test_full_export_retains_every_point_and_gain(self):
  r=export_paths(*self.fixture(20));self.assertFalse(r[1]['is_subset']);self.assertEqual(sum(len(x['paths']) for x in r[0]),7)
  for rx in r[0]:
   for ray in rx['paths']:
    self.assertEqual(ray['vertices_m'][-1],rx['position_m']);self.assertAlmostEqual(ray['loss_db'],-10*math.log10(ray['power_gain_linear']))
 def test_no_paths_and_no_interactions(self):
  cfg,ar,ai,valid,tau,vertices,kinds=self.fixture(5);valid[:]=False
  r=export_paths(cfg,ar,ai,valid,tau,vertices[:0],kinds[:0]);self.assertEqual(r[1]['computed_path_count'],0);self.assertIsNone(r[0][0]['received_power_dbm']);self.assertEqual(r[2],{})
if __name__=='__main__':unittest.main()
