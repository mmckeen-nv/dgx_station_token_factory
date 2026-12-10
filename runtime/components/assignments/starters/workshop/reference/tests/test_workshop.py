import copy
import unittest

import workshop


class TestValidateOrder(unittest.TestCase):
    def test_valid_normalized(self):
        rec = {"id": "1", "title": "t", "equipment": "e", "priority": 3, "status": "new", "extra": 5}
        out = workshop.validate_order(rec)
        self.assertEqual(out, rec)
        self.assertIsNot(out, rec)
        rec["extra"] = 9
        self.assertEqual(out["extra"], 5)

    def test_invalid(self):
        base = {"id": "1", "title": "t", "equipment": "e", "priority": 3, "status": "new"}
        for bad in [
            {},
            {"id": "", "title": "t", "equipment": "e", "priority": 3, "status": "new"},
            {"id": "1", "title": "t", "equipment": "e", "priority": True, "status": "new"},
            {"id": "1", "title": "t", "equipment": "e", "priority": 0, "status": "new"},
            {"id": "1", "title": "t", "equipment": "e", "priority": 3, "status": "x"},
        ]:
            with self.assertRaises(ValueError):
                workshop.validate_order(bad)

    def test_bool_priority_rejected(self):
        with self.assertRaises(ValueError):
            workshop.validate_order({"id": "1", "title": "t", "equipment": "e", "priority": True, "status": "new"})


class TestTransition(unittest.TestCase):
    def test_allowed(self):
        rec = {"id": "1", "title": "t", "equipment": "e", "priority": 3, "status": "new"}
        out = workshop.transition(rec, "assigned")
        self.assertEqual(out["status"], "assigned")
        self.assertEqual(rec["status"], "new")

    def test_invalid_edge(self):
        rec = {"id": "1", "title": "t", "equipment": "e", "priority": 3, "status": "done"}
        with self.assertRaises(ValueError):
            workshop.transition(rec, "canceled")

    def test_canceled_no_outgoing(self):
        rec = {"id": "1", "title": "t", "equipment": "e", "priority": 3, "status": "canceled"}
        with self.assertRaises(ValueError):
            workshop.transition(rec, "assigned")


class TestExportCsv(unittest.TestCase):
    def test_csv_injection(self):
        recs = [{"id": "=id", "title": "+t", "equipment": "-e", "priority": 1, "status": "new"}]
        s = workshop.export_csv(recs)
        self.assertIn("'=id", s)
        self.assertIn("'+t", s)
        self.assertIn("'-e", s)

    def test_input_unchanged(self):
        rec = {"id": "1", "title": "t", "equipment": "e", "priority": 3, "status": "new"}
        before = copy.deepcopy(rec)
        workshop.export_csv([rec])
        self.assertEqual(rec, before)


if __name__ == "__main__":
    unittest.main()
