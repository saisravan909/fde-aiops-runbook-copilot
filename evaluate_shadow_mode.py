"""
Shadow Mode Evaluation & Net Value Ledger Calculator
Evaluates AI runbook recommendations against actual human resolutions,
deducts engineer review drag, and enforces a 72-hour SLA stability hold.
Zero external dependencies (Python 3 standard library only).
"""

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

BLENDED_HOURLY_RATE = 120.0  # Blended engineering cost ($/hr)


def evaluate_shadow_run(records, hourly_rate):
    total_recurring = sum(1 for r in records if r[1])
    recommendations_made = [r for r in records if r[2] is not None]
    true_positives = [r for r in recommendations_made if r[2] == r[3]]
    settled_tickets = [r for r in true_positives if r[6] is True]

    # Core ML & Operational Metrics
    precision = (len(true_positives) / len(recommendations_made)) * 100 if recommendations_made else 0.0
    recall = (len(true_positives) / total_recurring) * 100 if total_recurring else 0.0
    sla_survival = (len(settled_tickets) / len(true_positives)) * 100 if true_positives else 0.0

    # Net Value Accounting (Deducts review drag & excludes tickets that reopened within 72 hrs)
    net_minutes_saved = sum(max(0.0, r[4] - r[5]) for r in settled_tickets)
    net_hours_saved = net_minutes_saved / 60.0
    net_cost_avoidance = net_hours_saved * hourly_rate

    print("=" * 64)
    print("FDE SHADOW MODE AUDIT & OPERATIONAL VALUE LEDGER SUMMARY")
    print("=" * 64)
    print(f"Total Recurring Target Tickets : {total_recurring}")
    print(f"AI Recommendations Surfaced    : {len(recommendations_made)}")
    print(f"Accurate Matches (True Pos)    : {len(true_positives)}")
    print(f"Survived 72-Hr SLA Hold        : {len(settled_tickets)}")
    print("-" * 64)
    print(f"Model Precision (Trust)        : {precision:.1f}%  (Target: >= 85.0%)")
    print(f"Model Recall (Coverage)        : {recall:.1f}%  (Target: >= 55.0%)")
    print(f"72-Hr SLA Survival Rate        : {sla_survival:.1f}%  (Target: >= 90.0%)")
    print("-" * 64)
    print(f"Net Engineering Time Freed     : {net_minutes_saved:.1f} mins ({net_hours_saved:.2f} hrs)")
    print(f"Net Verified Cost Avoidance    : ${net_cost_avoidance:,.2f} (@ ${hourly_rate:.0f}/hr)")
    print("=" * 64)


if __name__ == "__main__":
    evaluate_shadow_run(SAMPLE_SHADOW_TICKETS, BLENDED_HOURLY_RATE)
