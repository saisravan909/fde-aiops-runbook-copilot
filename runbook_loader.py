"""
Zero-dependency Runbook Contract Loader & Guardrail Validator.

Parses the YAML subset used by `runbook-contract.yaml` and `runbooks/*.yaml`,
loads all contracts indexed by `runbook_id`, and validates FDE governance,
secrets hygiene, health probes, rollback, and FinOps baseline fields.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent


def _strip_inline_comment(line: str) -> str:
    """Remove trailing `# ...` comments outside single or double quotes."""
    in_single = False
    in_double = False
    escaped = False
    for idx, ch in enumerate(line):
        if escaped:
            escaped = False
            continue
        if ch == "\\" and in_double:
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            if idx == 0 or line[idx - 1].isspace():
                return line[:idx].rstrip()
    return line.rstrip()


def _parse_scalar(raw: str) -> Any:
    """Convert a YAML scalar token into bool, int, float, None, or str."""
    value = raw.strip()
    if not value:
        return ""
    if (value.startswith('"') and value.endswith('"')) or (
        value.startswith("'") and value.endswith("'")
    ):
        return value[1:-1]

    lower = value.lower()
    if lower == "true":
        return True
    if lower == "false":
        return False
    if lower in {"null", "~"}:
        return None

    try:
        if "." in value:
            return float(value)
        return int(value)
    except ValueError:
        return value


def _split_key_value(content: str) -> tuple[str, str]:
    """Split `key: value` on the first colon outside quotes."""
    in_single = False
    in_double = False
    for idx, ch in enumerate(content):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == ":" and not in_single and not in_double:
            next_ch = content[idx + 1] if idx + 1 < len(content) else ""
            if idx + 1 == len(content) or next_ch.isspace():
                return content[:idx].strip(), content[idx + 1 :].strip()
    raise ValueError(f"Expected 'key: value' mapping entry, got: {content!r}")


def parse_yaml_subset(text: str) -> dict[str, Any]:
    """
    Parse the indentation-based YAML subset used by FDE runbook contracts.

    Supports nested mappings and lists of mappings/scalars.
    """
    tokens: list[tuple[int, str]] = []
    for raw_line in text.splitlines():
        cleaned = _strip_inline_comment(raw_line)
        if not cleaned.strip():
            continue
        indent = len(cleaned) - len(cleaned.lstrip(" "))
        tokens.append((indent, cleaned.lstrip(" ")))

    if not tokens:
        return {}

    def parse_block(index: int, expected_indent: int) -> tuple[Any, int]:
        _, first_content = tokens[index]
        if first_content.startswith("- "):
            return parse_list(index, expected_indent)
        return parse_dict(index, expected_indent)

    def parse_dict(index: int, expected_indent: int) -> tuple[dict[str, Any], int]:
        result: dict[str, Any] = {}
        while index < len(tokens):
            indent, content = tokens[index]
            if indent < expected_indent or content.startswith("- "):
                break
            if indent > expected_indent:
                raise ValueError(f"Unexpected indentation at: {content!r}")
            key, val_str = _split_key_value(content)
            index += 1
            if val_str == "":
                if index < len(tokens) and tokens[index][0] > indent:
                    nested, index = parse_block(index, tokens[index][0])
                    result[key] = nested
                else:
                    result[key] = {}
            else:
                result[key] = _parse_scalar(val_str)
        return result, index

    def parse_list(index: int, expected_indent: int) -> tuple[list[Any], int]:
        items: list[Any] = []
        while index < len(tokens):
            indent, content = tokens[index]
            if indent < expected_indent or not content.startswith("- "):
                break
            if indent > expected_indent:
                raise ValueError(f"Unexpected list indentation at: {content!r}")
            item_rest = content[2:].strip()
            index += 1
            if ":" in item_rest and (
                item_rest.endswith(":") or ": " in item_rest
            ):
                key, val_str = _split_key_value(item_rest)
                item_dict: dict[str, Any] = {}
                if val_str == "":
                    if index < len(tokens) and tokens[index][0] > indent:
                        nested, index = parse_block(index, tokens[index][0])
                        item_dict[key] = nested
                    else:
                        item_dict[key] = {}
                else:
                    item_dict[key] = _parse_scalar(val_str)
                if index < len(tokens) and tokens[index][0] > indent:
                    extra, index = parse_dict(index, tokens[index][0])
                    item_dict.update(extra)
                items.append(item_dict)
            elif item_rest == "":
                if index < len(tokens) and tokens[index][0] > indent:
                    nested, index = parse_block(index, tokens[index][0])
                    items.append(nested)
                else:
                    items.append(None)
            else:
                items.append(_parse_scalar(item_rest))
        return items, index

    parsed, _ = parse_dict(0, tokens[0][0])
    return parsed


def load_runbook_file(path: Path) -> dict[str, Any]:
    """Load and parse a single YAML runbook contract file."""
    data = parse_yaml_subset(path.read_text(encoding="utf-8"))
    data["_source_file"] = str(path)
    return data


def discover_runbook_paths(base_dir: Path | None = None) -> list[Path]:
    """Return the root `runbook-contract.yaml` plus any `runbooks/*.yaml` files."""
    root = base_dir or REPO_ROOT
    paths: list[Path] = []
    root_contract = root / "runbook-contract.yaml"
    if root_contract.is_file():
        paths.append(root_contract)
    runbooks_dir = root / "runbooks"
    if runbooks_dir.is_dir():
        paths.extend(sorted(runbooks_dir.glob("*.yaml")))
        paths.extend(sorted(runbooks_dir.glob("*.yml")))
    return paths


def load_runbooks(base_dir: Path | None = None) -> dict[str, dict[str, Any]]:
    """Load all discovered runbook contracts keyed by `runbook_id`."""
    contracts: dict[str, dict[str, Any]] = {}
    for path in discover_runbook_paths(base_dir):
        contract = load_runbook_file(path)
        runbook_id = contract.get("runbook_id")
        if not isinstance(runbook_id, str) or not runbook_id.strip():
            raise ValueError(f"Missing valid 'runbook_id' in {path}")
        if runbook_id in contracts:
            raise ValueError(
                f"Duplicate runbook_id {runbook_id!r} in {path} "
                f"(already loaded from {contracts[runbook_id]['_source_file']})"
            )
        contracts[runbook_id] = contract
    return contracts


def validate_runbook_contract(
    contract: dict[str, Any], source: str = "<contract>"
) -> list[str]:
    """Validate FDE governance, secrets, execution safety, and FinOps baseline."""
    errors: list[str] = []

    required_top = [
        "runbook_id",
        "title",
        "version",
        "owner_team",
        "risk_tier",
        "governance",
        "target_environment",
        "inputs",
        "credentials",
        "execution_steps",
        "finops_and_sla_baseline",
    ]
    for key in required_top:
        if key not in contract:
            errors.append(f"{source}: missing top-level section '{key}'")

    gov = contract.get("governance", {})
    if not isinstance(gov, dict):
        errors.append(f"{source}: 'governance' must be a mapping")
    else:
        if gov.get("pii_exposure") is not False:
            errors.append(f"{source}: governance.pii_exposure must be false")
        if gov.get("execution_mode") != "HUMAN_IN_THE_LOOP_REQUIRED":
            errors.append(
                f"{source}: governance.execution_mode must be HUMAN_IN_THE_LOOP_REQUIRED"
            )
        threshold = gov.get("min_confidence_threshold")
        if not isinstance(threshold, (int, float)) or not (0.0 < float(threshold) <= 1.0):
            errors.append(
                f"{source}: governance.min_confidence_threshold must be in (0.0, 1.0]"
            )
        if not gov.get("required_rbac_role"):
            errors.append(f"{source}: governance.required_rbac_role is required")
        if gov.get("audit_hash_required") is not True:
            errors.append(f"{source}: governance.audit_hash_required must be true")

    creds = contract.get("credentials", {})
    if not isinstance(creds, dict):
        errors.append(f"{source}: 'credentials' must be a mapping")
    else:
        if creds.get("hardcoded_secrets_allowed") is not False:
            errors.append(f"{source}: credentials.hardcoded_secrets_allowed must be false")
        if not creds.get("credential_alias"):
            errors.append(f"{source}: credentials.credential_alias is required")

    steps = contract.get("execution_steps", {})
    if not isinstance(steps, dict):
        errors.append(f"{source}: 'execution_steps' must be a mapping")
    else:
        for step_name in (
            "pre_check",
            "remediation_action",
            "post_check_health_probe",
            "rollback_procedure",
        ):
            step = steps.get(step_name)
            if not isinstance(step, dict) or not step.get("command"):
                errors.append(
                    f"{source}: execution_steps.{step_name}.command is required"
                )

    finops = contract.get("finops_and_sla_baseline", {})
    if not isinstance(finops, dict):
        errors.append(f"{source}: 'finops_and_sla_baseline' must be a mapping")
    else:
        mttr = finops.get("historical_manual_mttr_minutes")
        savings = finops.get("projected_gross_savings_minutes")
        hold_hrs = finops.get("sla_stability_hold_hours")
        if not isinstance(mttr, (int, float)) or mttr <= 0:
            errors.append(
                f"{source}: finops_and_sla_baseline.historical_manual_mttr_minutes must be > 0"
            )
        if not isinstance(savings, (int, float)) or savings <= 0:
            errors.append(
                f"{source}: finops_and_sla_baseline.projected_gross_savings_minutes must be > 0"
            )
        if not isinstance(hold_hrs, (int, float)) or hold_hrs < 1:
            errors.append(
                f"{source}: finops_and_sla_baseline.sla_stability_hold_hours must be >= 1"
            )

    return errors


def validate_all_runbooks(base_dir: Path | None = None) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Load and validate all runbook contracts; return (contracts, errors)."""
    contracts = load_runbooks(base_dir)
    all_errors: list[str] = []
    if not contracts:
        all_errors.append("No runbook contracts found.")
        return contracts, all_errors

    for runbook_id, contract in sorted(contracts.items()):
        source = contract.get("_source_file", runbook_id)
        all_errors.extend(validate_runbook_contract(contract, source=source))
    return contracts, all_errors


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate all FDE YAML runbook contracts and governance guardrails."
    )
    parser.add_argument(
        "--dir",
        type=Path,
        default=REPO_ROOT,
        help="Repository root directory containing runbook-contract.yaml and runbooks/.",
    )
    args = parser.parse_args()

    contracts, errors = validate_all_runbooks(args.dir)
    if errors:
        print("FAIL: Runbook guardrail validation failed:")
        for err in errors:
            print(f"  - {err}")
        return 1

    print(f"PASS: Validated {len(contracts)} FDE runbook contract(s):")
    for rb_id, contract in sorted(contracts.items()):
        gov = contract["governance"]
        finops = contract["finops_and_sla_baseline"]
        print(
            f"  - {rb_id}: {contract['title']} "
            f"(risk={contract['risk_tier']}, "
            f"threshold>={gov['min_confidence_threshold']:.0%}, "
            f"gross_savings={finops['projected_gross_savings_minutes']}m, "
            f"hold={finops['sla_stability_hold_hours']}h)"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
