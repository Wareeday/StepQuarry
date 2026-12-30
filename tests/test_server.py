import importlib.util
import unittest

from examples.quickstart import invoices
from stepquarry import Budget, Policy, RuntimeConfig


@unittest.skipUnless(importlib.util.find_spec("fastapi") and importlib.util.find_spec("httpx"),
                     "install server and test extras")
class ServiceTests(unittest.TestCase):
    def test_endpoints(self):
        from fastapi.testclient import TestClient
        from stepquarry.server import create_app
        app = create_app({"invoices": (invoices, Policy(["extract"]), Budget())},
                         "x"*40, RuntimeConfig(":memory:"))
        with TestClient(app) as client:
            self.assertEqual(client.get("/metrics").status_code, 401)
            client.headers.update({"Authorization": "Bearer " + "x"*40})
            payload = {"workflow": "invoices", "request_id": "one", "input": [{"total_cents": 5}]}
            self.assertEqual(client.post("/v1/runs", json=payload).status_code, 202)
            self.assertIn("completed", client.get("/v1/runs/one/events?follow=true").text)
            self.assertEqual(client.get("/v1/runs/one").json()["result"]["total_cents"], 5)
            self.assertIn("stepquarry_runs", client.get("/metrics").text)
            self.assertEqual(client.get("/v1/runs/missing").status_code, 404)
