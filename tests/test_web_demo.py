import http.client
import json
import threading
import unittest

from intenteval.web_demo import DemoServer, compare, presets


class DemoComparisonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.presets = presets()

    def test_relative_budget_is_visible(self):
        row = self.presets["relative_up-0000"]
        data = compare({"utterance": row["utterance"], "before": row["before"],
                        "preset_id": row["id"]}, self.presets)
        naive, guarded = data["results"]
        self.assertEqual(naive["state_after"]["budget"], 3500)
        self.assertEqual(guarded["state_after"]["budget"], 28000)
        self.assertFalse(naive["correctness"]["matched"])
        self.assertTrue(guarded["correctness"]["matched"])
        self.assertEqual(data["before"]["budget"], 24500)

    def test_label_removed_after_editing(self):
        row = self.presets["relative_up-0000"]
        data = compare({"utterance": row["utterance"], "before": {"budget": 10000},
                        "preset_id": row["id"]}, self.presets)
        self.assertIsNone(data["expected"])
        self.assertTrue(all(x["correctness"] is None for x in data["results"]))
        self.assertEqual(data["results"][1]["state_after"]["budget"], 13500)

    def test_cancel_keeps_state(self):
        row = self.presets["cancel_budget-0000"]
        data = compare({"utterance": row["utterance"], "before": row["before"],
                        "preset_id": row["id"]}, self.presets)
        self.assertEqual(data["results"][1]["state_after"], row["before"])
        self.assertEqual(data["results"][1]["proposal"]["decision"], "no_change")

    def test_tentative_separate_from_confirmed(self):
        row = self.presets["tentative-0000"]
        data = compare({"utterance": row["utterance"], "before": row["before"],
                        "preset_id": row["id"]}, self.presets)
        result = data["results"][1]["state_after"]
        self.assertEqual(result["budget"], row["before"]["budget"])
        self.assertEqual(result["tentative_budget"], 28000)

    def test_missing_base_clarifies(self):
        row = self.presets["no_base-0000"]
        data = compare({"utterance": row["utterance"], "before": row["before"],
                        "preset_id": row["id"]}, self.presets)
        self.assertEqual(data["results"][1]["proposal"]["decision"], "clarify")
        self.assertTrue(data["results"][1]["correctness"]["matched"])

    def test_hard_case_does_not_falsely_claim_correctness(self):
        row = self.presets["holdout-22"]
        data = compare({"utterance": row["utterance"], "before": row["before"],
                        "preset_id": row["id"]}, self.presets)
        self.assertIsNotNone(data["expected"])
        self.assertFalse(data["results"][1]["correctness"]["matched"])

    def test_invalid_state_is_rejected(self):
        for invalid in (-1, True, 1.5, 1000001):
            with self.subTest(invalid=invalid):
                with self.assertRaisesRegex(ValueError, "Starting budget"):
                    compare({"utterance":"hello", "before":{"budget":invalid}}, self.presets)


class HTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = DemoServer(0)
        cls.port = cls.server.server_port
        cls.worker = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.worker.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.worker.join(3)

    def request(self, method, path, payload=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.request(method, path, payload, headers or {})
            res = conn.getresponse()
            return res.status, res.read(), dict(res.getheaders())
        finally:
            conn.close()

    def test_home_html_and_presets(self):
        code, html, headers = self.request("GET", "/")
        self.assertEqual(code, 200)
        self.assertIn(b"Compare engines", html)
        self.assertIn(b"/api/compare",html)
        self.assertEqual(headers["Cache-Control"],"no-store")
        code, payload, _ = self.request("GET", "/api/presets")
        self.assertEqual(code,200)
        self.assertGreaterEqual(len(json.loads(payload)["presets"]),8)

    def test_compare_over_real_http(self):
        message = {"utterance":"Bump the budget by 3,500 please.",
                   "before":{"budget":24500,"preference":"portable projector"},
                   "preset_id":"relative_up-0000"}
        code, payload, _ = self.request("POST", "/api/compare", json.dumps(message),
                                        {"Content-Type":"application/json"})
        self.assertEqual(code,200)
        data = json.loads(payload)
        self.assertEqual([r["state_after"]["budget"] for r in data["results"]],[3500,28000])

    def test_bad_http_requests(self):
        code, _, _ = self.request("POST","/api/compare","{",{"Content-Type":"application/json"})
        self.assertEqual(code,400)
        code, _, _ = self.request("POST","/api/compare","{}")
        self.assertEqual(code,415)
        code, _, _ = self.request("GET","/api/presets",headers={"Host":"outside.example"})
        self.assertEqual(code,403)
        code, _, _ = self.request("POST","/api/compare","{}",{"Content-Type":"application/json","Origin":"https://outside.example"})
        self.assertEqual(code,403)
        code, _, _ = self.request("POST","/api/compare"," "*17000,{"Content-Type":"application/json"})
        self.assertEqual(code,400)
        code, _, _ = self.request("GET","/missing")
        self.assertEqual(code,404)

    def test_bound_only_to_loopback(self):
        self.assertEqual(self.server.server_address[0],"127.0.0.1")


if __name__ == "__main__":
    unittest.main()
