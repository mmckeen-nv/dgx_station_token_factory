import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from desktop_turn import prepare, fit_conversation, fit_aec_context
from guest_cycle import inspect


class NativeCycleTests(unittest.TestCase):
    def test_aec_token_budget_preserves_current_request_and_tool_results(self):
        from io import BytesIO

        current = [{"role":"user","content":"inspect the balcony"},
                   {"role":"assistant","tool_calls":[{"id":"cad"}]},
                   {"role":"tool","tool_call_id":"cad","content":"live FreeCAD receipt"}]
        system = {"role":"system","content":"worker instructions"}
        old = {"role":"user","content":"history" * 15000}
        body = {"messages":[system, old, *current], "tools":[], "max_tokens":8192}
        def tokenize(request, timeout):
            query = json.loads(request.data)
            self.assertEqual(query["tools"], [])
            count = 125000 if old in query["messages"] else 500
            return BytesIO(json.dumps({"count":count}).encode())
        with patch("urllib.request.urlopen", side_effect=tokenize):
            fit_aec_context(body)
        self.assertEqual(body["messages"], [system, *current])
        with patch("urllib.request.urlopen", side_effect=lambda *a, **kw: BytesIO(b'{"count":150000}')):
            # A single irreducible turn must fail visibly.
            with self.assertRaises(OverflowError):
                fit_aec_context({"messages":[system, old]})

    def test_interactive_turn_and_current_tool_pairs_survive(self):
        body={"messages":[{"role":"system","content":"policy"},
                          {"role":"user","content":"inspect my geometry"},
                          {"role":"assistant","content":"tracking"}]}
        original=list(body["messages"])
        self.assertFalse(prepare(body,"cfd"))
        self.assertEqual(body["messages"],original)
        body["messages"] += [{"role":"user","content":"[Heartbeat] Design and test distinct airfoil sections continuously"},
                             {"role":"assistant","tool_calls":[{"id":"turn-a"}]},
                             {"role":"tool","tool_call_id":"turn-a","content":"mesh result"}]
        self.assertTrue(prepare(body,"cfd"))
        self.assertEqual([m["role"] for m in body["messages"]],["system","user","assistant","tool"])
        self.assertEqual(body["messages"][-1]["tool_call_id"],"turn-a")

    def test_operator_steer_only_follows_same_native_conversation(self):
        command={"role":"user","content":"Pause work until I resume."}
        self.assertFalse(prepare({"messages":[command]},"aec"))
        heartbeat={"role":"user","content":"[Heartbeat] Continue the original Cliff House design"}
        original={"messages":[command,heartbeat]}
        self.assertTrue(prepare(original,"aec"))
        self.assertIn(command,original["messages"])
        independent={"messages":[heartbeat]}
        prepare(independent,"aec")
        self.assertNotIn(command,independent["messages"])

    def test_large_manual_turn_keeps_tool_pairs(self):
        old=[{"role":"user","content":"old"},{"role":"assistant","content":"x"*900}]
        current=[{"role":"user","content":"my new request"},{"role":"assistant","tool_calls":[{"id":"worker"}]},
                 {"role":"tool","tool_call_id":"worker","content":"value"}]
        fixed={"role":"system","content":"policy"}
        body={"messages":[fixed]+old+current}
        fit_conversation(body,550)
        self.assertEqual(body["messages"],[fixed]+current)

    def test_dwell_and_fresh_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp)
            project=home/"Documents/CFD"
            project.mkdir(parents=True)
            lock=types.SimpleNamespace(LK_LOCK=1,locking=lambda *args: None)
            with patch.dict(sys.modules,msvcrt=lock),patch("guest_cycle.Path.home",return_value=home),patch.dict("os.environ",LOCALAPPDATA=tmp),patch("guest_cycle.native_evidence") as evidence, patch("guest_cycle.finished_desktop_turn") as completed:
                evidence.return_value=None
                first=inspect("CFD")
                self.assertEqual(inspect("CFD")["directory"], first["directory"])
                (Path(first["directory"])/"worker-result.txt").write_text("test fixture")
                evidence.return_value={"at":1000}
                completed.return_value=None
                self.assertEqual(inspect("CFD")["phase"],"finish")
                completed.return_value=1030
                with patch("guest_cycle.time.time",return_value=1030):
                    self.assertEqual(inspect("CFD")["secondsRemaining"],120)
                with patch("guest_cycle.time.time",return_value=1149):
                    self.assertEqual(inspect("CFD")["secondsRemaining"],1)
                with patch("guest_cycle.time.time",return_value=1150):
                    successor=inspect("CFD")
                self.assertNotEqual(successor["id"],first["id"])
                self.assertEqual(list(Path(successor["directory"]).iterdir()),[])
                self.assertEqual(json.loads((project/"live-cycles/current.json").read_text())["id"],successor["id"])


if __name__ == "__main__":
    unittest.main()
