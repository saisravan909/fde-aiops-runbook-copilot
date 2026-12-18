"""
NLP Log Similarity Matcher (Track A Capstone Implementation)
Matches incoming operational error logs against historical resolved incidents
using zero-dependency TF-IDF cosine similarity, PII scrubbing, and a
confidence gate before surfacing a YAML runbook for human approval.
"""

import argparse
from collections import Counter
import math
import re
from typing import Any

from runbook_loader import load_runbooks

DEFAULT_CONFIDENCE_THRESHOLD = 0.85

# Patterns scrubbed before indexing or matching to enforce pii_exposure: false
_PII_PATTERNS = [
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[REDACTED_EMAIL]"),
    (re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"), "[REDACTED_IP]"),
    (
        re.compile(r"\b(account_id|user_id|token|password|secret)=([^\s,;]+)", re.IGNORECASE),
        r"\1=[REDACTED]",
    ),
]

_REDACTED_PLACEHOLDER = re.compile(r"\[REDACTED(?:_[A-Z]+)?\]")
_TOKEN_PATTERN = re.compile(r"[a-z0-9_.-]+")

# Historical resolved incidents mapped to runbook IDs from the blueprint
SAMPLE_HISTORICAL_INCIDENTS = [
    (
        "midtier-worker.service heap memory exhausted worker thread stuck GC pause",
        "RB-104",
    ),
    (
        "OutOfMemoryError worker thread pool blocked on midtier-worker.service heap reclamation needed",
        "RB-104",
    ),
    (
        "postgres connection pool exhausted max_connections reached waiting for idle client",
        "RB-108",
    ),
    (
        "database timeout acquiring connection from pool active connections at limit",
        "RB-108",
    ),
    (
        "disk usage exceeded 95 percent on /var/log rotated archive cleanup failed",
        "RB-115",
    ),
    (
        "no space left on device /var/log journald logs filling root volume",
        "RB-115",
    ),
    (
        "redis session cache OOM maxmemory reached evicting keys client buffer full",
        "RB-112",
    ),
    (
        "redis-server high memory fragmentation evicted_keys spiking cache latency",
        "RB-112",
    ),
]

SAMPLE_INCOMING_LOGS = [
    # High-confidence match to RB-104 with PII that must be scrubbed first
    "10.24.8.15 ops-lead@example.com midtier-worker.service heap memory exhausted worker thread stuck GC pause",
    # High-confidence match to RB-108 with account_id PII
    "postgres connection pool exhausted max_connections reached waiting for idle client account_id=ACC-99412",
    # Novel / low-confidence incident -> should fall back to MANUAL_TRIAGE
    "TLS certificate handshake failed on external payment webhook gateway",
]


def scrub_pii(text: str) -> str:
    """Mask emails, IPv4 addresses, and sensitive key-value pairs in log text."""
    scrubbed = text
    for pattern, replacement in _PII_PATTERNS:
        scrubbed = pattern.sub(replacement, scrubbed)
    return scrubbed


def tokenize(text: str) -> list[str]:
    """Normalize text into lowercase tokens, ignoring redacted PII markers."""
    without_markers = _REDACTED_PLACEHOLDER.sub(" ", text)
    return _TOKEN_PATTERN.findall(without_markers.lower())


def _cosine_similarity(vec_a: dict[str, float], vec_b: dict[str, float]) -> float:
    """Compute cosine similarity between two sparse TF-IDF vectors."""
    if not vec_a or not vec_b:
        return 0.0

    # Iterate over the smaller dict for the dot product
    if len(vec_a) > len(vec_b):
        vec_a, vec_b = vec_b, vec_a

    dot_product = sum(weight * vec_b[term] for term, weight in vec_a.items() if term in vec_b)
    if dot_product == 0.0:
        return 0.0

    norm_a = math.sqrt(sum(weight * weight for weight in vec_a.values()))
    norm_b = math.sqrt(sum(weight * weight for weight in vec_b.values()))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0

    return min(1.0, dot_product / (norm_a * norm_b))


class TfidfLogMatcher:
    """Pure-Python TF-IDF cosine similarity matcher with contract-driven confidence gates."""

    def __init__(
        self,
        runbook_contracts: dict[str, dict[str, Any]] | None = None,
    ) -> None:
        self._idf: dict[str, float] = {}
        self._default_idf: float = 1.0
        self._corpus_vectors: list[tuple[str, dict[str, float]]] = []
        self._contracts: dict[str, dict[str, Any]] = runbook_contracts or {}

    def fit(
        self,
        incidents: list[tuple[str, str]],
        runbook_contracts: dict[str, dict[str, Any]] | None = None,
    ) -> None:
        """Build IDF weights and TF-IDF vectors from (log_text, runbook_id) pairs."""
        if not incidents:
            raise ValueError("Cannot fit matcher on an empty incident list.")
        if runbook_contracts is not None:
            self._contracts = runbook_contracts

        tokenized_docs: list[tuple[str, list[str]]] = []
        doc_freq: Counter[str] = Counter()

        for raw_log, runbook_id in incidents:
            tokens = tokenize(scrub_pii(raw_log))
            tokenized_docs.append((runbook_id, tokens))
            doc_freq.update(set(tokens))

        num_docs = len(tokenized_docs)
        # Smooth IDF avoids zero division and keeps rare error terms weighted higher
        self._default_idf = math.log(1 + num_docs) + 1.0
        self._idf = {
            term: math.log((1 + num_docs) / (1 + freq)) + 1.0
            for term, freq in doc_freq.items()
        }

        self._corpus_vectors = [
            (runbook_id, self._vectorize(tokens))
            for runbook_id, tokens in tokenized_docs
        ]

    def _vectorize(self, tokens: list[str]) -> dict[str, float]:
        """Convert tokens into a TF-IDF weight dictionary."""
        if not tokens:
            return {}
        counts = Counter(tokens)
        total = len(tokens)
        return {
            term: (count / total) * self._idf.get(term, self._default_idf)
            for term, count in counts.items()
        }

    def _resolve_threshold(
        self, runbook_id: str | None, override: float | None
    ) -> tuple[float, str]:
        """Determine the confidence threshold from CLI override, YAML contract, or default."""
        if override is not None:
            return override, "override"
        if runbook_id and runbook_id in self._contracts:
            gov = self._contracts[runbook_id].get("governance", {})
            contract_thresh = gov.get("min_confidence_threshold")
            if isinstance(contract_thresh, (int, float)):
                return float(contract_thresh), "contract"
        return DEFAULT_CONFIDENCE_THRESHOLD, "default"

    def predict(
        self,
        log_text: str,
        threshold: float | None = None,
    ) -> dict[str, object]:
        """
        Match an incoming log to the closest runbook and apply the confidence gate.

        When `threshold` is omitted, uses `min_confidence_threshold` from the
        matched runbook's YAML contract if loaded, falling back to
        `DEFAULT_CONFIDENCE_THRESHOLD`.
        """
        if not self._corpus_vectors:
            raise RuntimeError("Matcher must be fitted with fit() before calling predict().")
        if threshold is not None and not 0.0 <= threshold <= 1.0:
            raise ValueError("threshold must be between 0.0 and 1.0.")

        cleaned_log = scrub_pii(log_text)
        query_vec = self._vectorize(tokenize(cleaned_log))

        best_runbook = None
        best_score = 0.0
        for runbook_id, corpus_vec in self._corpus_vectors:
            score = _cosine_similarity(query_vec, corpus_vec)
            if score > best_score:
                best_score = score
                best_runbook = runbook_id

        effective_threshold, threshold_source = self._resolve_threshold(
            best_runbook, threshold
        )
        confidence = round(best_score, 4)
        meets_threshold = (
            confidence >= effective_threshold and best_runbook is not None
        )

        contract = self._contracts.get(best_runbook or "", {})
        gov = contract.get("governance", {})
        finops = contract.get("finops_and_sla_baseline", {})

        return {
            "scrubbed_log": cleaned_log,
            "best_candidate": best_runbook,
            "confidence": confidence,
            "threshold": effective_threshold,
            "threshold_source": threshold_source,
            "recommended_runbook": best_runbook if meets_threshold else None,
            "decision": "SURFACE_RUNBOOK" if meets_threshold else "MANUAL_TRIAGE",
            "runbook_title": contract.get("title"),
            "execution_mode": gov.get("execution_mode"),
            "required_rbac_role": gov.get("required_rbac_role"),
            "projected_gross_savings_minutes": finops.get(
                "projected_gross_savings_minutes"
            ),
        }


def _print_result(index: int, result: dict[str, object]) -> None:
    """Format and print a single log-matching decision."""
    rec = result["recommended_runbook"] or "None (Manual Triage)"
    title = f" — {result['runbook_title']}" if result.get("runbook_title") and result["recommended_runbook"] else ""
    print(f"[{index}] Scrubbed Log : {result['scrubbed_log']}")
    print(f"    Best Candidate: {result['best_candidate']} | Confidence: {result['confidence']:.2%}")
    print(
        f"    Gate (>= {result['threshold']:.0%}, {result['threshold_source']}): "
        f"{result['decision']} -> Recommended: {rec}{title}"
    )
    if result.get("recommended_runbook") and result.get("required_rbac_role"):
        print(
            f"    Governance    : {result['execution_mode']} | RBAC: {result['required_rbac_role']}"
        )
    print("-" * 64)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Match incoming error logs to FDE runbooks using TF-IDF similarity."
    )
    parser.add_argument(
        "--log",
        type=str,
        help="Optional single error log string to evaluate instead of the sample batch.",
    )
    parser.add_argument(
        "--threshold",
        type=float,
        default=None,
        help=(
            "Optional global confidence gate override (0.0-1.0). "
            "Defaults to each runbook contract's min_confidence_threshold."
        ),
    )
    args = parser.parse_args()

    contracts = load_runbooks()
    matcher = TfidfLogMatcher(runbook_contracts=contracts)
    matcher.fit(SAMPLE_HISTORICAL_INCIDENTS)

    logs = [args.log] if args.log else SAMPLE_INCOMING_LOGS

    print("=" * 64)
    print("FDE AIOPS LOG SIMILARITY MATCHER (SHADOW / PRE-APPROVAL GATE)")
    print(f"Loaded {len(contracts)} YAML runbook contract(s)")
    print("=" * 64)
    for idx, raw_log in enumerate(logs, start=1):
        result = matcher.predict(raw_log, threshold=args.threshold)
        _print_result(idx, result)


if __name__ == "__main__":
    main()
