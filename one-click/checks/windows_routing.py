"""Exercise Windows admission without submitting any requests to inference providers."""
import importlib.util
import sys
import types
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch

SOURCE = Path(__file__).resolve().parents[2] / "runtime/windows/opt/adaptive_policy.py"


class RoutingTests(unittest.TestCase):
    def setUp(self):
        self.cfg = dict(enabled=True, overflow_enabled=True)
        cloud = dict(id="hosted", enabled=True, available=True, active=0, max_output_tokens=8192, max_concurrency=2)
        self.ext = types.SimpleNamespace(load=lambda: self.cfg, SITE={},
                                         model_status=Mock(return_value=[cloud]))
        self.enterContext(patch.dict(sys.modules, {
            "local_telemetry": types.SimpleNamespace(events=lambda: []),
            "switchyard.libsy": types.SimpleNamespace(algorithms=None, Step=None),
            "external_routing": self.ext,
        }))
        self.enterContext(patch.object(sys, "path", sys.path.copy()))
        spec = importlib.util.spec_from_file_location("policy", SOURCE)
        p = self.p = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(p)
        self.glm = dict(healthy=True, slots=32, running=2, waiting=0, kv=.1,
                        ttft_s=5, itl_s=.20, service_s=9)
        p.metrics = lambda: {p.GLM:self.glm, p.QWEN:dict(healthy=False)}
        async def stage(body, worker):
            return (p.GLM if worker == "hard" else p.QWEN), {}
        p.stage = stage

    def call(self, worker="ordinary", reserve=False):
        return self.p.choose(worker, {"messages":[]}, {}, reserve)

    def test_long_estimate_does_not_mean_overflow(self):
        model, receipt = self.call()
        self.assertGreater(receipt["scores_seconds"][model], 20)
        self.assertEqual(model, self.p.GLM)
        self.ext.model_status.assert_not_called()

    def test_all_slots_reserved_atomically(self):
        self.glm["running"] = 0
        with ThreadPoolExecutor(12) as pool:
            routed = list(pool.map(lambda n: self.call(str(n), True), range(40)))
        self.assertEqual(sum(model == self.p.GLM for model, _ in routed), 32)
        self.assertEqual(sum(model == "hosted" for model, _ in routed), 8)
        self.p.release_admission(next(iter(self.p.admissions)))
        self.assertEqual(self.call()[0], self.p.GLM)

    def test_single_transient_wait_does_not_spill_a_batch(self):
        self.glm["waiting"] = 1
        self.assertEqual(self.call()[0], self.p.GLM)
        self.glm["sustained_wait"] = True
        self.assertEqual(self.call()[0], "hosted")

    def test_pressure_and_controls(self):
        for key, value in [("waiting",2), ("running",32), ("kv",.91), ("healthy",False)]:
            with patch.dict(self.glm, {key:value}):
                self.assertEqual(self.call()[0], "hosted")
                with patch.dict(self.cfg, overflow_enabled=False):
                    self.assertEqual(self.call()[0], self.p.GLM)
        self.assertEqual(self.call("hard")[1]["reason"], "difficulty")
        self.assertEqual(self.call("hard")[0], "hosted")
        self.cfg["enabled"] = False
        self.assertEqual(self.call("hard")[0], self.p.GLM)

    def test_provider_policy_and_unavailability(self):
        self.ext.SITE = {"policy":"provider-first"}
        self.assertEqual(self.call()[0], "hosted")
        self.ext.model_status.return_value = []
        self.assertEqual(self.call()[0], self.p.GLM)

    def test_server_context_with_output_reserve(self):
        response = Mock()
        response.read.return_value = b'{"count":150000,"max_model_len":155000}'
        with patch.object(self.p.urllib.request, "urlopen", return_value=response):
            body = {"messages":[{"role":"user","content":"x"*100000}]}
            self.assertTrue(self.p.context_fits(body, self.p.GLM))
            body["max_tokens"] = 8192
            self.assertFalse(self.p.context_fits(body, self.p.GLM))


if __name__ == "__main__":
    unittest.main()
