import copy
import unittest
from layout_rules import validate

def fixture():
    p={'width':12,'height':8,'tile_m':1,'tiles':[
      {'id':'press','x':2,'y':2,'w':2,'h':2,'clearance':1,'ports':[[2,4]]},
      {'id':'store','x':7,'y':2,'w':2,'h':2,'clearance':1,'ports':[[7,4]]}],
      'aisles':[[x,4] for x in range(12)],'exits':[[0,4]],
      'routes':[{'from':'press','to':'store','item':'panel','cells':[[x,4] for x in range(2,8)]}]}
    return p,{'nodes':[{'id':'press'},{'id':'store'}],'edges':[{'from':'press','to':'store','item':'panel'}]}
class Rules(unittest.TestCase):
    def test_valid(self):
        p,g=fixture();self.assertTrue(validate(p,g)['valid'])
    def rejects(self,edit):
        p,g=fixture();edit(p,g)
        with self.assertRaises(ValueError):validate(p,g)
    def test_overlap(self):self.rejects(lambda p,g:p['tiles'][1].update(x=3))
    def test_clearance(self):self.rejects(lambda p,g:p['tiles'][1].update(x=4))
    def test_unbound(self):self.rejects(lambda p,g:g['nodes'].append({'id':'robot'}))
    def test_aisle_machine(self):self.rejects(lambda p,g:p['aisles'].append([2,2]))
    def test_disconnected(self):self.rejects(lambda p,g:p['aisles'].remove([5,4]))
    def test_route_teleport(self):self.rejects(lambda p,g:p['routes'][0]['cells'].pop(2))
    def test_missing_route(self):self.rejects(lambda p,g:p['routes'].clear())
    def test_rotation_bounds(self):self.rejects(lambda p,g:p['tiles'][0].update(w=10,rotation=90))
if __name__=='__main__':unittest.main()
