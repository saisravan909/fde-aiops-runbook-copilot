# Forward Deployed Engineering (FDE) Blueprint: Human-in-the-Loop AIOps Co-Pilot

`License: MIT` &bull; `Python 3.11+` &bull; `5-Phase FDE Lifecycle` &bull; `Capstone Projects & FDE Upskilling`

> **Bridging frontline operations, AI solution design, and human-in-the-loop governance.**  
> Maintained by **Sai Sravan Cherukuri** (`@saisravan909`) — IT Program Manager, Forward Deployed Delivery Lead & Capstone Mentor.  
> **Built for Builders & Learners:** Includes hands-on **Capstone Projects** for students and professionals looking to upskill into **Forward Deployed Engineering (FDE)** roles.

---

## 1. Why This Project Exists

In modern IT and cloud operations, AI initiatives rarely fail because we lack algorithms—they fail in the gap between frontline operators and engineering teams.

When a routine server, database, or pipeline alert fires, engineers often spend 30 to 45 minutes digging through logs and outdated documentation just to confirm a fix they have run dozens of times before. At the same time, letting AI execute unsupervised commands in production creates unacceptable risk, and most teams lack an honest way to verify whether automation actually holds up after a ticket closes.

This repository provides a **vendor-neutral, Human-in-the-Loop AIOps & FinOps starter blueprint** built around two core ideas:
1. **Humans Stay in Control:** AI surfaces high-confidence runbook recommendations, but an authorized engineer reviews the YAML contract and clicks **Approve** before anything runs.
2. **Verified Outcomes Over Guesswork:** Time and cost savings are counted only after subtracting human verification time (*Triage Drag*) and confirming the fix remains stable over a defined **Stability Hold** window.

---

## 2. End-to-End Workflow (How It Works)

```mermaid
flowchart LR
    A["1. System Telemetry"] --> B{"2. Confidence Gate"}
    B -- "Below Threshold" --> C["Standard Manual Triage"]
    B -- "Meets Threshold" --> D["3. Surface YAML Runbook"]
    D --> E{"4. Human Approval"}
    E -- "Dismissed" --> C
    E -- "Approved" --> F["5. Run Action and Health Probe"]
    F --> G["6. Stability Hold and ROI Audit"]
```

---

## 3. The 5-Phase FDE Delivery Lifecycle

This blueprint follows a repeatable **5-Phase Forward Deployed Engineering (FDE)** pipeline—moving an operational bottleneck from frontline discovery to permanent team ownership:

```mermaid
flowchart LR
    P1["1. Discover - Scope and Baseline"] --> P2["2. Build - Runbooks and Gates"]
    P2 --> P3["3. Deploy - Shadow Validation"]
    P3 --> P4["4. Transfer - Team Handoff"]
    P4 --> P5["5. Communicate - Verified ROI"]
```

| FDE Phase | Core Objective | Key FDE Activities | Repo Artifact |
| :--- | :--- | :--- | :--- |
| **1. Discover** | Isolate high-friction operational bottlenecks | Embed with frontline operators, identify top 10–15 recurring incident patterns, and lock historical MTTR baselines. | Problem Charter & Baseline Spec |
| **2. Build** | Prototype governed, modular workflows | Configure similarity matching, author idempotent YAML runbooks with health probes, and wire CI/CD checks. | `runbook-contract.yaml` & `.github/workflows/` |
| **3. Deploy** | Validate accuracy safely in live operations | Run a read-only **Shadow Mode** alongside live tickets to measure Precision, Recall, and review drag before enabling execution. | `evaluate_shadow_mode.py` |
| **4. Transfer** | Hand off ownership to the operations team | Deliver self-documenting Git runbooks, rollback steps, and hands-on workshops so operators own the system permanently. | Ops Runbook & Transfer Guide |
| **5. Communicate** | Quantify net ROI & scale across teams | Deduct review drag and reopens, reconcile *Reported* vs. *Verified* savings with stakeholders, and publish a scaling guide. | Net Value Ledger Scorecard |

---

## 4. Customizable Guardrail Ideas (Adapt to Your Domain)

Every organization and capstone project has different risk tolerances. Rather than locking you into rigid rules, this template provides **5 modular guardrail patterns** in `runbook-contract.yaml` and `evaluate_shadow_mode.py` that you can customize for your own use case:

| Guardrail Category | Default Example in Repo | How You Can Customize It for Your Project |
| :--- | :--- | :--- |
| **1. Data Privacy & Hygiene** | `pii_exposure: false` (machine telemetry only) | Add regex scrubbers or schema filters to strip customer emails, account IDs, or sensitive payloads before model training. |
| **2. Confidence Threshold Gate** | `min_confidence_threshold: 0.85` (85%) | Raise to `0.92` for high-risk production databases, or lower to `0.75` for low-risk read-only diagnostics. |
| **3. Execution & Approval Mode** | `HUMAN_IN_THE_LOOP_REQUIRED` | Keep manual approval for state-changing actions, or test automated execution strictly in non-production sandboxes. |
| **4. Secrets & Access Control** | `hardcoded_secrets_allowed: false` + RBAC role tag | Map `required_rbac_role` and `credential_alias` to your team's IAM roles, cloud secret manager, or environment variables. |
| **5. Post-Action Stability Hold** | `sla_stability_hold_hours: 72` | Adjust the verification window (e.g., `24 hrs` for fast CI/CD builds, `72 hrs` for infrastructure stability) before booking ROI. |

---

## 5. Repository Structure

```text
fde-aiops-runbook-copilot/
├── .github/
│   └── workflows/
│       └── validate-runbook.yml   # Automated CI/CD guardrail check, tests & Shadow Mode runner
├── dashboard/
│   └── index.html                 # Interactive Value Ledger UI (Track B)
├── runbooks/
│   ├── RB-108.yaml                # PostgreSQL connection pool drain contract (Track C)
│   ├── RB-112.yaml                # Redis session cache eviction contract (Track C)
│   └── RB-115.yaml                # Log volume rotation & disk cleanup contract (Track C)
├── LICENSE                        # Open MIT License for educational & portfolio reuse
├── README.md                      # Architecture overview, FDE lifecycle & capstone guide
├── dashboard_server.py            # Zero-dependency HTTP server & JSON API for the Value Ledger UI
├── evaluate_shadow_mode.py        # Shadow Mode evaluator (live matcher + sample) & Net ROI ledger
├── matcher.py                     # Zero-dependency TF-IDF log similarity matcher & PII scrubber (Track A)
├── runbook-contract.yaml          # Root runbook contract template (RB-104)
├── runbook_loader.py              # Zero-dependency YAML contract loader & guardrail validator
├── test_matcher.py                # Unit tests for PII scrubbing, TF-IDF matching & contract gates
└── test_pipeline.py               # End-to-end tests for validator, FinOps ledger & dashboard server
```

---

## 6. Quick Start (Run in GitHub Actions or Locally)

### Option A: Zero-Terminal Cloud Run (GitHub Actions)
Every push or Pull Request to `main` automatically triggers `.github/workflows/validate-runbook.yml`, which validates all YAML contracts, runs the `unittest` suite, and executes the Shadow Mode evaluator in GitHub's cloud. Click the **Actions** tab at the top of this repository to inspect live runs.

### Option B: Run Locally in 10 Seconds
Requires **Python 3.11+** (uses the Python standard library only—no external packages needed):

```bash
python runbook_loader.py
python matcher.py
python evaluate_shadow_mode.py
python -m unittest discover -v
```

### Option C: Launch the Interactive Value Ledger UI
```bash
python dashboard_server.py
```
Then open `http://127.0.0.1:8765` in your browser to explore Precision/Recall threshold trade-offs, Net ROI after review drag, the YAML runbook library, and live PII-scrubbed log matching.

---

## 7. Capstone Projects & FDE Upskilling Track

Whether you are a **high school or college student** building a capstone project or an **IT professional / Program Manager upskilling into a Forward Deployed Engineer (FDE)** role, this repository is built to be forked and extended right in your browser:

### How to Fork & Customize (5 Steps)
1. **Fork This Repository:** Click **Fork** in the top-right corner of this page to copy the project into your own GitHub account.
2. **Pick Your Operational Domain:** Choose a real-world bottleneck to model (e.g., *cloud server recovery*, *database connection pool triage*, *CI/CD build failure routing*, or *automated helpdesk ticket tagging*).
3. **Customize Your Guardrails & Runbook:** Edit `runbook-contract.yaml` (or add new contracts like `RB-105.yaml`) defining your domain's guardrails, inputs, health probes, and rollback commands.
4. **Evaluate Precision, Recall & Net ROI:** Add 15–20 realistic test cases to `SAMPLE_SHADOW_TICKETS` inside `evaluate_shadow_mode.py` and tune your confidence gate to balance accuracy and coverage.
5. **Validate via Pull Request:** Commit your changes and watch GitHub Actions automatically verify your YAML guardrails and Python metrics!

### Choose-Your-Track Capstone Projects
| Capstone Track | Target Audience | What You Will Build | Skills Demonstrated |
| :--- | :--- | :--- | :--- |
| **Track A: NLP Log Similarity Matcher** | CS / Data Science Students | Build `matcher.py` using TF-IDF or embeddings to match incoming error logs against historical resolved tickets. | Python, NLP Similarity, Threshold Tuning |
| **Track B: Interactive Value Ledger UI** | Web / Full-Stack Builders | Build a lightweight HTML/JS or Streamlit dashboard visualizing Precision, Recall, Triage Drag, and Net ROI. | Frontend Visualization, FinOps Metrics |
| **Track C: Multi-Domain Runbook Library** | IT PMs & Aspiring FDEs | Create 3–5 self-documenting YAML runbooks (Database, Kubernetes, CI/CD) with custom CI schema validation. | FDE Solution Design, YAML Contracts, DevSecOps |

---

## 8. Connect & Collaborate

* **Author & Mentor:** Sai Sravan Cherukuri (`@saisravan909`)
* **License:** Released under the [MIT License](LICENSE) — free to fork, learn from, and adapt with attribution.
