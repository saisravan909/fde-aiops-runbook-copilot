"""Unit tests for the zero-dependency NLP log similarity matcher."""

import unittest

from matcher import (
    DEFAULT_CONFIDENCE_THRESHOLD,
    SAMPLE_HISTORICAL_INCIDENTS,
    TfidfLogMatcher,
    scrub_pii,
)


class TestLogMatcher(unittest.TestCase):
    def setUp(self) -> None:
        self.matcher = TfidfLogMatcher()
        self.matcher.fit(SAMPLE_HISTORICAL_INCIDENTS)

    def test_scrub_pii_masks_sensitive_fields(self) -> None:
        raw = "User alice@company.com failed from 192.168.1.44 account_id=ACC123 token=secret99"
        cleaned = scrub_pii(raw)
        self.assertNotIn("alice@company.com", cleaned)
        self.assertNotIn("192.168.1.44", cleaned)
        self.assertNotIn("ACC123", cleaned)
        self.assertNotIn("secret99", cleaned)
        self.assertIn("[REDACTED_EMAIL]", cleaned)
        self.assertIn("[REDACTED_IP]", cleaned)

    def test_high_confidence_match_surfaces_runbook(self) -> None:
        log = "midtier-worker.service heap memory exhausted worker thread stuck GC pause"
        result = self.matcher.predict(log, threshold=DEFAULT_CONFIDENCE_THRESHOLD)
        self.assertEqual(result["recommended_runbook"], "RB-104")
        self.assertEqual(result["decision"], "SURFACE_RUNBOOK")
        self.assertGreaterEqual(result["confidence"], DEFAULT_CONFIDENCE_THRESHOLD)

    def test_novel_log_triggers_manual_triage(self) -> None:
        log = "TLS certificate handshake failed on external payment webhook gateway"
        result = self.matcher.predict(log, threshold=DEFAULT_CONFIDENCE_THRESHOLD)
        self.assertIsNone(result["recommended_runbook"])
        self.assertEqual(result["decision"], "MANUAL_TRIAGE")
        self.assertLess(result["confidence"], DEFAULT_CONFIDENCE_THRESHOLD)

    def test_noisy_log_with_single_keyword_stays_below_threshold(self) -> None:
        log = "unexpected billing invoice retry failure mentioning postgres audit event"
        result = self.matcher.predict(log, threshold=DEFAULT_CONFIDENCE_THRESHOLD)
        self.assertIsNone(result["recommended_runbook"])
        self.assertEqual(result["decision"], "MANUAL_TRIAGE")
        self.assertLess(result["confidence"], DEFAULT_CONFIDENCE_THRESHOLD)

    def test_predict_before_fit_raises(self) -> None:
        unfitted = TfidfLogMatcher()
        with self.assertRaises(RuntimeError):
            unfitted.predict("some log message")

    def test_invalid_threshold_raises(self) -> None:
        with self.assertRaises(ValueError):
            self.matcher.predict("some log message", threshold=1.5)

    def test_contract_threshold_and_metadata_applied(self) -> None:
        from runbook_loader import load_runbooks

        contracts = load_runbooks()
        contract_matcher = TfidfLogMatcher(runbook_contracts=contracts)
        contract_matcher.fit(SAMPLE_HISTORICAL_INCIDENTS)

        pg_log = "postgres connection pool exhausted max_connections reached waiting for idle client"
        pg_result = contract_matcher.predict(pg_log)
        self.assertEqual(pg_result["recommended_runbook"], "RB-108")
        self.assertEqual(pg_result["threshold"], 0.88)
        self.assertEqual(pg_result["threshold_source"], "contract")
        self.assertEqual(pg_result["execution_mode"], "HUMAN_IN_THE_LOOP_REQUIRED")

        redis_log = "redis session cache OOM maxmemory reached evicting keys client buffer full"
        redis_result = contract_matcher.predict(redis_log)
        self.assertEqual(redis_result["recommended_runbook"], "RB-112")
        self.assertEqual(redis_result["threshold"], 0.85)


if __name__ == "__main__":
    unittest.main()
