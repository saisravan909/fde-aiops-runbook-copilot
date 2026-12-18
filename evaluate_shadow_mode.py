"""
Shadow Mode Evaluation & Net Value Ledger Calculator
Evaluates AI runbook recommendations against actual human resolutions,
deducts engineer review drag (including false-positive and reopened triage),
and enforces a 72-hour SLA stability hold.

Supports both the static `SAMPLE_SHADOW_TICKETS` baseline and end-to-end
live shadow evaluation powered by `matcher.TfidfLogMatcher` + YAML runbook
contracts from `runbook_loader.py`.
Zero external dependencies (Python 3 standard library only).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

from matcher import SAMPLE_HISTORICAL_INCIDENTS, TfidfLogMatcher
from runbook_loader import load_runbooks

SAMPLE_SHADOW_TICKETS = [
    # (ticket_id, is_recurring_target, ai_recommended_rb, actual_human_rb, gross_min_saved, review_drag_min, survived_72hr_sla)
    ("INC-1001", True,  "RB-104", "RB-104", 25.0, 4.5, True),
    ("INC-1002", True,  "RB-104", "RB-104", 25.0, 4.0, True),
    ("INC-1003", True,  "RB-108", "RB-108", 30.0, 5.0, True),
    ("INC-1004", True,  "RB-104", "RB-112", 25.0, 6.0, False),  # False positive match
    ("INC-1005", True,  "RB-108", "RB-108", 30.0, 4.5, False),  # Right fix, but reopened within 72 hrs
    ("INC-1006", True,  None,     "RB-104",  0.0, 0.0, True),   # Missed opportunity (below 85% confidence)
    ("INC-1007", True,  "RB-115", "RB-115", 20.0, 3.5, True),
    ("INC-1008", True,  "RB-115", "RB-115", 20.0, 4.0, True),
    ("INC-1009", True,  None,     "RB-108",  0.0, 0.0, True),   # Missed opportunity
    ("INC-1010", False, None,     "CUSTOM",  0.0, 0.0, True),   # Out-of-scope novel incident
]

# Realistic shadow-mode ticket stream with raw error logs (including PII to scrub)
SAMPLE_LIVE_SHADOW_TICKETS: list[dict[str, Any]] = [
    {
        "ticket_id": "INC-2001",
        "log": "10.14.22.9 midtier-worker.service heap memory exhausted worker thread stuck GC pause",
        "is_recurring_target": True,
        "actual_human_rb": "RB-104",
        "review_drag_min": 4.5,
        "survived_72hr_sla": True,
    },
    {
        "ticket_id": "INC-2002",
        "log": "ops-oncall@example.com OutOfMemoryError worker thread pool blocked on midtier-worker.service heap reclamation needed",
        "is_recurring_target": True,
        "actual_human_rb": "RB-104",
        "review_drag_min": 4.0,
        "survived_72hr_sla": True,
    },
    {
        "ticket_id": "INC-2003",
        "log": "postgres connection pool exhausted max_connections reached waiting for idle client account_id=ACC-8821",
        "is_recurring_target": True,
        "actual_human_rb": "RB-108",
        "review_drag_min": 5.0,
        "survived_72hr_sla": True,
    },
    {
        "ticket_id": "INC-2004",
        "log": "database timeout acquiring connection from pool active connections at limit",
        "is_recurring_target": True,
        "actual_human_rb": "RB-108",
        "review_drag_min": 4.5,
        "survived_72hr_sla": False,  # Right fix, reopened within 72-hr hold
    },
    {
        "ticket_id": "INC-2005",
        "log": "disk usage exceeded 95 percent on /var/log rotated archive cleanup failed",
        "is_recurring_target": True,
        "actual_human_rb": "RB-115",
        "review_drag_min": 3.5,
        "survived_72hr_sla": True,
    },
    {
        "ticket_id": "INC-2006",
        "log": "no space left on device /var/log journald logs filling root volume",
        "is_recurring_target": True,
        "actual_human_rb": "RB-115",
        "review_drag_min": 4.0,
        "survived_72hr_sla": True,
    },
    {
        "ticket_id": "INC-2007",
        "log": "redis session cache OOM maxmemory reached evicting keys client buffer full",
        "is_recurring_target": True,
        "actual_human_rb": "RB-112",
        "review_drag_min": 4.5,
        "survived_72hr_sla": True,
    },
    {
        "ticket_id": "INC-2008",
        "log": "midtier-worker.service heap memory exhausted worker thread stuck during redis session cache outage",
        "is_recurring_target": True,
        "actual_human_rb": "RB-112",
        "review_drag_min": 6.0,
        "survived_72hr_sla": False,  # Misrouted false positive -> wasted review drag
    },
    {
        "ticket_id": "INC-2009",
        "log": "intermittent application latency spike near postgres replica failover",
        "is_recurring_target": True,
        "actual_human_rb": "RB-108",
        "review_drag_min": 0.0,
        "survived_72hr_sla": True,  # Below threshold -> missed opportunity
    },
    {
        "ticket_id": "INC-2010",
        "log": "TLS certificate handshake failed on external payment webhook gateway user_id=USR-19",
        "is_recurring_target": False,
        "actual_human_rb": "CUSTOM",
        "review_drag_min": 0.0,
        "survived_72hr_sla": True,  # Out-of-scope novel incident -> correctly skipped
    },
]

BLENDED_HOURLY_RATE = 120.0  # Blended engineering cost ($/hr)

TARGET_PRECISION_PCT = 85.0
TARGET_RECALL_PCT = 55.0
TARGET_SLA_SURVIVAL_PCT = 90.0


def compute_shadow_metrics(
    records: list[tuple[Any, ...]], hourly_rate: float = BLENDED_HOURLY_RATE
) -> dict[str, Any]:
    """
    Compute ML accuracy and FinOps Net Value Ledger metrics from tuple records.

    Deducts review drag for ALL surfaced recommendations (settled wins as well
    as false positives and reopened tickets) so net savings cannot be inflated.
    """
    total_tickets = len(records)
    total_recurring = sum(1 for r in records if r[1])
    recommendations_made = [r for r in records if r[2] is not None]
    true_positives = [r for r in recommendations_made if r[2] == r[3]]
    false_positives = [r for r in recommendations_made if r[2] != r[3]]
    settled_tickets = [r for r in true_positives if r[6] is True]
    reopened_true_positives = [r for r in true_positives if r[6] is not True]
    missed_opportunities = [
        r for r in records if r[1] and r[2] is None
    ]

    precision = (
        (len(true_positives) / len(recommendations_made)) * 100
        if recommendations_made
        else 0.0
    )
    recall = (
        (len(true_positives) / total_recurring) * 100 if total_recurring else 0.0
    )
    sla_survival = (
        (len(settled_tickets) / len(true_positives)) * 100
        if true_positives
        else 0.0
    )

    gross_minutes_saved = sum(float(r[4]) for r in settled_tickets)
    settled_review_drag = sum(float(r[5]) for r in settled_tickets)
    wasted_review_drag = sum(
        float(r[5]) for r in false_positives + reopened_true_positives
    )
    total_review_drag = settled_review_drag + wasted_review_drag
    net_minutes_saved = max(0.0, gross_minutes_saved - total_review_drag)
    net_hours_saved = net_minutes_saved / 60.0
    net_cost_avoidance = net_hours_saved * hourly_rate

    return {
        "total_tickets": total_tickets,
        "total_recurring": total_recurring,
        "recommendations_surfaced": len(recommendations_made),
        "true_positives": len(true_positives),
        "false_positives": len(false_positives),
        "reopened_matches": len(reopened_true_positives),
        "settled_tickets": len(settled_tickets),
        "missed_opportunities": len(missed_opportunities),
        "precision_pct": round(precision, 2),
        "recall_pct": round(recall, 2),
        "sla_survival_pct": round(sla_survival, 2),
        "gross_minutes_saved": round(gross_minutes_saved, 2),
        "settled_review_drag_minutes": round(settled_review_drag, 2),
        "wasted_review_drag_minutes": round(wasted_review_drag, 2),
        "total_review_drag_minutes": round(total_review_drag, 2),
        "net_minutes_saved": round(net_minutes_saved, 2),
        "net_hours_saved": round(net_hours_saved, 4),
        "net_cost_avoidance": round(net_cost_avoidance, 2),
        "hourly_rate": hourly_rate,
        "targets_met": {
            "precision": precision >= TARGET_PRECISION_PCT,
            "recall": recall >= TARGET_RECALL_PCT,
            "sla_survival": sla_survival >= TARGET_SLA_SURVIVAL_PCT,
        },
    }


def evaluate_live_shadow(
    tickets: list[dict[str, Any]] | None = None,
    hourly_rate: float = BLENDED_HOURLY_RATE,
    threshold_override: float | None = None,
    base_dir: Path | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """
    Run `TfidfLogMatcher` against YAML runbook contracts on live shadow tickets.

    Returns (metrics, enriched_ticket_rows, loaded_contracts).
    """
    contracts = load_runbooks(base_dir)
    matcher = TfidfLogMatcher(runbook_contracts=contracts)
    matcher.fit(SAMPLE_HISTORICAL_INCIDENTS)

    ticket_list = tickets if tickets is not None else SAMPLE_LIVE_SHADOW_TICKETS
    records: list[tuple[Any, ...]] = []
    enriched_rows: list[dict[str, Any]] = []

    for ticket in ticket_list:
        prediction = matcher.predict(ticket["log"], threshold=threshold_override)
        rec_rb = prediction["recommended_runbook"]

        gross_min = 0.0
        if rec_rb and rec_rb in contracts:
            finops = contracts[rec_rb].get("finops_and_sla_baseline", {})
            gross_min = float(finops.get("projected_gross_savings_minutes", 0.0))

        drag_min = float(ticket["review_drag_min"]) if rec_rb is not None else 0.0
        survived = bool(ticket["survived_72hr_sla"])

        records.append(
            (
                ticket["ticket_id"],
                bool(ticket["is_recurring_target"]),
                rec_rb,
                ticket["actual_human_rb"],
                gross_min,
                drag_min,
                survived,
            )
        )

        if rec_rb is None:
            outcome = "OUT_OF_SCOPE_SKIPPED" if not ticket["is_recurring_target"] else "MISSED_OPPORTUNITY"
        elif rec_rb != ticket["actual_human_rb"]:
            outcome = "FALSE_POSITIVE"
        elif not survived:
            outcome = "REOPENED_WITHIN_SLA"
        else:
            outcome = "VERIFIED_SAVINGS"

        enriched_rows.append(
            {
                "ticket_id": ticket["ticket_id"],
                "scrubbed_log": prediction["scrubbed_log"],
                "is_recurring_target": bool(ticket["is_recurring_target"]),
                "best_candidate": prediction["best_candidate"],
                "confidence": prediction["confidence"],
                "threshold_used": prediction["threshold"],
                "threshold_source": prediction["threshold_source"],
                "ai_recommended_rb": rec_rb,
                "actual_human_rb": ticket["actual_human_rb"],
                "gross_min_saved": gross_min,
                "review_drag_min": drag_min,
                "survived_72hr_sla": survived,
                "outcome": outcome,
            }
        )

    metrics = compute_shadow_metrics(records, hourly_rate=hourly_rate)
    return metrics, enriched_rows, contracts


def build_dashboard_payload(
    hourly_rate: float = BLENDED_HOURLY_RATE,
    base_dir: Path | None = None,
) -> dict[str, Any]:
    """Build complete JSON payload for the Interactive Value Ledger UI."""
    contract_metrics, rows, contracts = evaluate_live_shadow(
        hourly_rate=hourly_rate, base_dir=base_dir
    )

    sweep: list[dict[str, Any]] = []
    for step in range(50, 100, 5):
        thresh = round(step / 100.0, 2)
        m, _, _ = evaluate_live_shadow(
            hourly_rate=hourly_rate,
            threshold_override=thresh,
            base_dir=base_dir,
        )
        sweep.append({"threshold": thresh, **m})

    runbook_summaries = [
        {
            "runbook_id": rb_id,
            "title": c["title"],
            "version": c["version"],
            "owner_team": c["owner_team"],
            "risk_tier": c["risk_tier"],
            "min_confidence_threshold": c["governance"]["min_confidence_threshold"],
            "execution_mode": c["governance"]["execution_mode"],
            "required_rbac_role": c["governance"]["required_rbac_role"],
            "historical_manual_mttr_minutes": c["finops_and_sla_baseline"][
                "historical_manual_mttr_minutes"
            ],
            "projected_gross_savings_minutes": c["finops_and_sla_baseline"][
                "projected_gross_savings_minutes"
            ],
            "sla_stability_hold_hours": c["finops_and_sla_baseline"][
                "sla_stability_hold_hours"
            ],
        }
        for rb_id, c in sorted(contracts.items())
    ]

    return {
        "hourly_rate": hourly_rate,
        "targets": {
            "precision_pct": TARGET_PRECISION_PCT,
            "recall_pct": TARGET_RECALL_PCT,
            "sla_survival_pct": TARGET_SLA_SURVIVAL_PCT,
        },
        "contract_mode_metrics": contract_metrics,
        "tickets": rows,
        "runbooks": runbook_summaries,
        "threshold_sweep": sweep,
    }


def print_shadow_summary(metrics: dict[str, Any], header: str) -> None:
    """Print the formatted FDE Shadow Mode & Value Ledger report."""
    print("=" * 64)
    print(header)
    print("=" * 64)
    print(f"Total Recurring Target Tickets : {metrics['total_recurring']}")
    print(f"AI Recommendations Surfaced    : {metrics['recommendations_surfaced']}")
    print(f"Accurate Matches (True Pos)    : {metrics['true_positives']}")
    print(f"Survived 72-Hr SLA Hold        : {metrics['settled_tickets']}")
    print("-" * 64)
    print(
        f"Model Precision (Trust)        : {metrics['precision_pct']:.1f}%  "
        f"(Target: >= {TARGET_PRECISION_PCT:.1f}%)"
    )
    print(
        f"Model Recall (Coverage)        : {metrics['recall_pct']:.1f}%  "
        f"(Target: >= {TARGET_RECALL_PCT:.1f}%)"
    )
    print(
        f"72-Hr SLA Survival Rate        : {metrics['sla_survival_pct']:.1f}%  "
        f"(Target: >= {TARGET_SLA_SURVIVAL_PCT:.1f}%)"
    )
    print("-" * 64)
    print(f"Gross Time Saved (Settled)     : {metrics['gross_minutes_saved']:.1f} mins")
    print(
        f"Review Drag Deducted (All)     : -{metrics['total_review_drag_minutes']:.1f} mins "
        f"(settled: {metrics['settled_review_drag_minutes']:.1f}m, "
        f"false-pos/reopened: {metrics['wasted_review_drag_minutes']:.1f}m)"
    )
    print(
        f"Net Engineering Time Freed     : {metrics['net_minutes_saved']:.1f} mins "
        f"({metrics['net_hours_saved']:.2f} hrs)"
    )
    print(
        f"Net Verified Cost Avoidance    : ${metrics['net_cost_avoidance']:,.2f} "
        f"(@ ${metrics['hourly_rate']:.0f}/hr)"
    )
    print("=" * 64)


def evaluate_shadow_run(records: list[tuple[Any, ...]], hourly_rate: float) -> dict[str, Any]:
    """Compute and print the shadow-mode Value Ledger summary for tuple records."""
    metrics = compute_shadow_metrics(records, hourly_rate=hourly_rate)
    print_shadow_summary(
        metrics, "FDE SHADOW MODE AUDIT & OPERATIONAL VALUE LEDGER SUMMARY"
    )
    return metrics


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Evaluate Shadow Mode Precision, Recall, SLA Survival, and Net ROI."
    )
    parser.add_argument(
        "--mode",
        choices=("sample", "live"),
        default="live",
        help="Evaluation mode: 'live' runs TfidfLogMatcher + YAML contracts; 'sample' uses SAMPLE_SHADOW_TICKETS.",
    )
    parser.add_argument(
        "--hourly-rate",
        type=float,
        default=BLENDED_HOURLY_RATE,
        help=f"Blended engineering hourly rate in USD (default: {BLENDED_HOURLY_RATE}).",
    )
    parser.add_argument(
        "--threshold",
        type=float,
        default=None,
        help="Optional confidence threshold override (0.0-1.0) in live mode.",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        default=None,
        help="Optional path to export the full dashboard JSON payload.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit with code 1 if Precision, Recall, or SLA Survival targets are not met.",
    )
    args = parser.parse_args()

    if args.mode == "sample":
        metrics = evaluate_shadow_run(SAMPLE_SHADOW_TICKETS, args.hourly_rate)
    else:
        metrics, _, _ = evaluate_live_shadow(
            hourly_rate=args.hourly_rate,
            threshold_override=args.threshold,
        )
        print_shadow_summary(
            metrics,
            "FDE LIVE SHADOW MODE AUDIT (MATCHER + YAML RUNBOOK CONTRACTS)",
        )

    if args.json_out is not None:
        payload = build_dashboard_payload(hourly_rate=args.hourly_rate)
        args.json_out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"Exported dashboard JSON payload to {args.json_out}")

    if args.strict and not all(metrics["targets_met"].values()):
        print("FAIL: One or more Shadow Mode SLA/ML targets were not met.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
