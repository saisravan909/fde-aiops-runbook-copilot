# Forward Deployed Engineering (FDE) Blueprint: Human-in-the-Loop AIOps Runbook Co-Pilot

[![FDE Guardrail & Shadow Mode Validation](https://github.com)](https://github.com)
[![License: MIT](https://shields.io)](LICENSE)
[![Python 3.11+](https://shields.io)](https://python.org)
[![FDE Lifecycle](https://shields.io)](#3-the-5-phase-fde-delivery-lifecycle)
[![PRs Welcome](https://shields.io)](#6-for-capstone-students--builders-how-to-fork--customize)

> **Bridging frontline operations, AI solution design, and human-in-the-loop governance.**  
> Maintained by **[Sai Sravan Cherukuri](https://github.com)** — IT Program Manager, Forward Deployed Delivery Lead & Capstone Mentor.

---

## 1. Why This Project Exists

In modern enterprise IT operations, AI initiatives rarely fail because we lack algorithms—they fail in the gap between frontline operators and engineering teams. 

When a routine server, middleware, or batch alert fires at 2:00 AM, engineers often spend 30 to 45 minutes digging through logs and outdated wikis just to confirm a fix they have run dozens of times before. At the same time, letting AI execute unsupervised shell commands in production creates unacceptable risk, and most teams lack an honest way to prove whether automation actually holds up after a ticket closes.

This repository provides a **vendor-neutral, Human-in-the-Loop AIOps & FinOps reference architecture** built around two core principles:
1. **Humans Stay in the Driver's Seat:** AI surfaces high-confidence runbook recommendations (`>= 85%` similarity match), but an authorized engineer always reviews the contract and clicks **Approve & Execute**.
2. **No "Grading Your Own Homework":** Savings and time reclaimed are credited only after deducting human verification time (*Triage Drag*) and confirming the system stays healthy for **72 hours** without reopening.

---

## 2. End-to-End Architecture (How It Works)

GitHub natively renders the architecture flow below:

```mermaid
flowchart LR
    A[1. Machine Telemetry<br/>Alerts & Metrics<br/>Zero PII] --> B{2. Confidence Gate<br/>ML Similarity >= 85%?}
    B -- No (< 85%) --> C[Stay Silent<br/>Standard Manual Triage]
    B -- Yes (>= 85%) --> D[3. Agent Workspace Card<br/>Surface Vetted YAML Runbook]
    D --> E{4. Human-in-the-Loop<br/>RBAC Engineer Approves?}
    E -- Dismissed --> C
    E -- Approved --> F[5. Governed Execution<br/>Pre-Check -> Action -> Health Probe]
    F --> G[6. 72-Hr SLA Hold<br/>Deduct Review Drag & Verify Stability]
    G --> H[(Audited Value Ledger<br/>Net Hours & FinOps ROI)]
## 3. The 5-Phase FDE Delivery Lifecycle

This blueprint follows a repeatable **5-Phase Forward Deployed Engineering (FDE)** pipeline—moving an operational bottleneck from initial frontline discovery to permanent team ownership, with an explicit **Exit Gate** between every phase:

```mermaid
flowchart LR
    P1["1. Discover<br/>Baseline & Data Hygiene"] -->|Gate: Zero PII &<br/>Baseline Locked| P2["2. Build<br/>YAML Runbooks & ML"]
    P2 -->|Gate: CI Lint &<br/>RBAC Verified| P3["3. Deploy<br/>60-Day Shadow Mode"]
    P3 -->|Gate: >=85% Precision<br/>& 72-Hr SLA Hold| P4["4. Transfer<br/>Ops Handoff & Docs"]
    P4 -->|Gate: Team Trained &<br/>Runbooks Owned| P5["5. Communicate<br/>Attested ROI & Scale"]
