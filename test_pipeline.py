"""End-to-end tests for runbook validation, shadow evaluation, and Value Ledger server."""

import json
import threading
import unittest
from urllib.request import Request, urlopen

from dashboard_server import create_server
from evaluate_shadow_mode import (
    BLENDED_HOURLY_RATE,
    SAMPLE_SHADOW_TICKETS,
    build_dashboard_payload,
    compute_shadow_metrics,
    evaluate_live_shadow,
)
from runbook_loader import load_runbooks, validate_all_runbooks, validate_runbook_contract


class TestRunbookLoaderAndValidator(unittest.TestCase):
    def test_all_repo_runbooks_load_and_validate(self) -> None:
        contracts, errors = validate_all_runbooks()
        self.assertEqual(errors, [])
        self.assertEqual(
            sorted(contracts.keys()),
            ["RB-104", "RB-108", "RB-112", "RB-115"],
        )

    def test_validator_rejects_pii_exposure_and_missing_rollback(self) -> None:
        contracts = load_runbooks()
        broken = dict(contracts["RB-104"])
        broken["governance"] = dict(broken["governance"], pii_exposure=True)
        broken["execution_steps"] = {
            k: v
            for k, v in broken["execution_steps"].items()
            if k != "rollback_procedure"
        }
        errors = validate_runbook_contract(broken, source="broken.yaml")
        self.assertTrue(any("pii_exposure" in e for e in errors))
        self.assertTrue(any("rollback_procedure" in e for e in errors))


class TestShadowModeAndFinOpsLedger(unittest.TestCase):
    def test_compute_shadow_metrics_deducts_false_positive_and_reopened_drag(self) -> None:
        metrics = compute_shadow_metrics(SAMPLE_SHADOW_TICKETS, hourly_rate=BLENDED_HOURLY_RATE)
        self.assertEqual(metrics["gross_minutes_saved"], 120.0)
        self.assertEqual(metrics["settled_review_drag_minutes"], 21.0)
        self.assertEqual(metrics["wasted_review_drag_minutes"], 10.5)
        self.assertEqual(metrics["net_minutes_saved"], 88.5)
        self.assertAlmostEqual(metrics["net_cost_avoidance"], 177.0)

    def test_live_shadow_evaluation_and_payload(self) -> None:
        metrics, rows, contracts = evaluate_live_shadow()
        self.assertGreaterEqual(len(contracts), 4)
        self.assertEqual(len(rows), 10)
        self.assertGreaterEqual(metrics["precision_pct"], 85.0)
        self.assertGreaterEqual(metrics["recall_pct"], 55.0)

        payload = build_dashboard_payload()
        self.assertEqual(len(payload["threshold_sweep"]), 10)
        self.assertEqual(len(payload["runbooks"]), len(contracts))


class TestDashboardServer(unittest.TestCase):
    def test_dashboard_endpoints(self) -> None:
        server = create_server("127.0.0.1", 0)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urlopen(f"http://127.0.0.1:{port}/") as resp:
                self.assertEqual(resp.status, 200)
                html = resp.read().decode("utf-8")
                self.assertIn("Interactive Value Ledger", html)

            with urlopen(f"http://127.0.0.1:{port}/api/ledger?hourly_rate=150") as resp:
                self.assertEqual(resp.status, 200)
                ledger = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(ledger["hourly_rate"], 150.0)
                self.assertGreaterEqual(len(ledger["runbooks"]), 4)

            req = Request(
                f"http://127.0.0.1:{port}/api/predict",
                data=json.dumps(
                    {"log": "10.0.0.5 alice@example.com postgres connection pool exhausted max_connections reached waiting for idle client"}
                ).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(req) as resp:
                self.assertEqual(resp.status, 200)
                pred = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(pred["recommended_runbook"], "RB-108")
                self.assertNotIn("alice@example.com", pred["scrubbed_log"])
                self.assertNotIn("10.0.0.5", pred["scrubbed_log"])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
