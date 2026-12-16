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
    def test_in_place_edit_needs_real_geometry(self):
        from guest_cycle import changed_design
        from zipfile import ZipFile
        def cad(path, geometry, label):
            with ZipFile(path, 'w') as z:
                z.writestr("Body.brp",geometry)
                z.writestr("Document.xml",f'<Document label="{label}"/>')
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)/'cycle'
            folder.mkdir()
            master=folder.parent/'master.FCStd'
            doc=folder/'Cliff-House-working.FCStd'
            cad(master,'original','master')
            cad(doc,'original','metadata only')
            self.assertFalse(changed_design(doc,folder,master))
            cad(doc,'new geometry','revision')
            self.assertTrue(changed_design(doc,folder,master))
            self.assertFalse(changed_design(master,folder,master))
            self.assertFalse(changed_design(doc,folder,folder/'missing.FCStd'))
            other=folder/'duplicate.FCStd'
            cad(other,'new geometry','duplicate')
            self.assertFalse(changed_design(other,folder,master))

    def test_native_summary_room(self):
        prompt = ("You are a summarization agent creating a context checkpoint. "
                  "Produce only the structured summary\nTarget ~10000 tokens.")
        for kind in ("aec", "cfd"):
            for cap in (None, 3000):
                data = {"messages": [{"role":"user", "content":prompt}]}
                if cap:
                    data["max_completion_tokens"] = cap
                self.assertFalse(prepare(data, kind))
                self.assertEqual(data.get("max_tokens"), None if cap else 8192)
                self.assertIn("Target ~3600 tokens.",data["messages"][0]["content"])
            ordinary = {"messages":[{"role":"user","content":"Inspect a model"}]}
            prepare(ordinary,kind)
            self.assertNotIn("max_tokens",ordinary)

    def test_aec_warmup_retries_only_token_count(self):
        from io import BytesIO
        from urllib.error import HTTPError
        body = {"messages":[{"role":"user","content":"v"*95000}]}
        original = json.dumps(body)
        with patch("time.sleep") as sleep, patch("urllib.request.urlopen", side_effect=[
            ConnectionResetError(), HTTPError("local",503,"warming",{},None),
            BytesIO(b'{"count":24000}')]) as request:
            fit_aec_context(body)
        self.assertEqual(sleep.call_count,2)
        self.assertEqual(request.call_count,3)
        self.assertEqual(json.dumps(body), original)
        with patch("time.sleep") as sleep, patch("urllib.request.urlopen",
                side_effect=HTTPError("local",400,"bad request",{},None)):
            with self.assertRaises(HTTPError):
                fit_aec_context(body)
        sleep.assert_not_called()
        with patch("time.monotonic",side_effect=[0,91]), patch("urllib.request.urlopen",
                side_effect=ConnectionResetError()):
            with self.assertRaisesRegex(OSError, "tokenizer unavailable"):
                fit_aec_context(body)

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
