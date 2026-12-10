import unittest
from shapely.geometry import box
from vertical_geometry import interval, partition_plan, occupied_intervals

class VerticalGeometry(unittest.TestCase):
    def test_osm_top_is_not_added_twice(self):
        p={'height':155,'min_height':143,'sources':[{'dataset':'OpenStreetMap'}]}
        self.assertEqual(interval(p)[:2],(143,155))
    def test_generic_extent_has_explicit_distinct_semantics(self):
        self.assertEqual(interval({'height':3,'min_height':10})[:2],(10,13))
    def test_parent_height_is_roof_bound(self):
        self.assertEqual(interval({'min_height':143},{'height':155})[:2],(143,155))
    def test_invalid_inverted_source_is_rejected(self):
        with self.assertRaises(ValueError):
            interval({'height':10,'min_height':15,'sources':[{'provider':'osm'}]})
    def test_stack_and_real_gap(self):
        rows=[dict(id='a',bottom=0,top=143),dict(id='b',bottom=143,top=155),dict(id='c',bottom=160,top=163)]
        self.assertEqual([r[:2] for r in occupied_intervals(rows)],[[0,155],[160,163]])
    def test_plan_partition_preserves_underlying_parts(self):
        rows=[dict(id='a',geometry=box(0,0,2,2),bottom=0,top=5),dict(id='b',geometry=box(1,0,3,2),bottom=10,top=13)]
        cells=partition_plan(rows)
        self.assertAlmostEqual(sum(g.area for g,_ in cells),6)
        overlap=[(g,a) for g,a in cells if len(a)==2]
        self.assertAlmostEqual(sum(g.area for g,_ in overlap),2)
        self.assertEqual([x[:2] for x in occupied_intervals(overlap[0][1])],[[0,5],[10,13]])
        for i,(a,_) in enumerate(cells):
            for b,_ in cells[i+1:]:
                self.assertLess(a.intersection(b).area,1e-9)

if __name__=='__main__':unittest.main()
