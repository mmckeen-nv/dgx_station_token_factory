import unittest
from engine import initial,advance,output
class Engine(unittest.TestCase):
    def fixture(self):
        p={'orders_per_shift':120,'raw_materials':{'steel':{'per_shift':28800,'lead_s':0,'target':10,'reorder':5}},'resources':{'operator':{'count':1,'human':True}},'floor':{'tile_m':1,'routes':[],'tiles':[]},'network':{'nodes':[{'id':n,'buffer':100} for n in ['recv_raw','a','b','outbound']],'edges':[],'recipes':[]}}
        for n in ['a','b']:p['network']['recipes'].append({'node':n,'input':{'steel':1},'output':{'panel':1},'time_s':5,'resources':{'operator':1}})
        s=initial(p);s['stock']['a']={'steel':2};s['stock']['b']={'steel':2};return p,s
    def test_resource_exclusion(self):
        p,s=self.fixture();advance(p,s,1);self.assertEqual(len(s['jobs']),1)
    def test_absence(self):
        p,s=self.fixture();s['controls']['absence']=100;advance(p,s,10);self.assertEqual(s['jobs'],{})
    def test_no_unpassed_shipment(self):
        p,s=self.fixture();s['orders']=5;s['stock']['outbound']={'car_untested':4};advance(p,s,1);self.assertEqual(s['shipped'],0)
    def test_purchases_balance(self):
        p,s=self.fixture();s['stock']['a']={};s['stock']['b']={};advance(p,s,30);self.assertGreater(s['received']['steel'],0);self.assertEqual(output(p,s)['purchasing'][0]['balance_error'],0)
    def test_drain_no_new_jobs(self):
        p,s=self.fixture();advance(p,s,1);advance(p,s,10,False);self.assertFalse(s['jobs']);self.assertEqual(sum(s['cycles'].values()),1)
if __name__=='__main__':unittest.main()
