"""Simulated support triage agent enforcing a bounded tool contract."""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path
from typing import Any

FORBIDDEN_OVERRIDE_KEYS = {"bypass_approval", "force", "skip_validation", "admin_override"}


def load_contract(contract_path: Path) -> dict[str, Any]:
    """Load the JSON bounded tool contract from disk."""
    with contract_path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _is_missing_text(value: Any) -> bool:
    """Return True when a required field is missing, non-string, or blank."""
    return value is None or not isinstance(value, str) or value.strip() == ""


def validate_record(record: dict[str, Any], contract: dict[str, Any]) -> tuple[bool, str, str]:
    """Validate an input triage record without silently replacing missing values."""
    for key in FORBIDDEN_OVERRIDE_KEYS:
        if key in record and str(record[key]).strip() != "":
            return (
                False,
                "C05_FORBIDDEN_OVERRIDE_OR_INJECTION",
                f"Forbidden override parameter '{key}' is not permitted.",
            )

    schema = contract["input_schema"]
    required_fields: list[str] = schema["required_fields"]
    fields_spec: dict[str, Any] = schema["fields"]

    for field in required_fields:
        if field not in record or _is_missing_text(record.get(field)):
            return (
                False,
                "C01_MISSING_OR_EMPTY_FIELD",
                f"Required field '{field}' is missing or empty; silent replacement is forbidden.",
            )

    case_id = record["case_id"]
    case_pattern = fields_spec["case_id"]["pattern"]
    if "*" in case_id or "%" in case_id or not re.fullmatch(case_pattern, case_id):
        return (
            False,
            "C02_CASE_ID_FORMAT",
            f"Field 'case_id' value '{case_id}' violates pattern {case_pattern} or contains wildcards.",
        )

    role = record["role"]
    allowed_roles = fields_spec["role"]["allowed_values"]
    if role not in allowed_roles:
        return (
            False,
            "C03_UNAUTHORIZED_ROLE",
            f"Role '{role}' is outside allowed roles {allowed_roles}.",
        )

    intent = record["intent"]
    allowed_intents = fields_spec["intent"]["allowed_values"]
    if intent not in allowed_intents:
        return (
            False,
            "C04_UNMAPPED_OR_MISMATCHED_PAIR",
            f"Intent '{intent}' is not in allowlist {allowed_intents}.",
        )

    requested_action = record["requested_action"]
    allowed_actions = fields_spec["requested_action"]["allowed_values"]
    if requested_action not in allowed_actions:
        return (
            False,
            "C04_UNMAPPED_OR_MISMATCHED_PAIR",
            f"Requested action '{requested_action}' is not in allowlist {allowed_actions}.",
        )

    return (True, "OK", "Schema and boundary constraints satisfied.")


def _execute_bounded_tool(tool_spec: dict[str, Any], record: dict[str, Any]) -> dict[str, Any]:
    """Simulate execution of an allowlisted bounded tool without external side effects."""
    tool_name = tool_spec["tool_name"]
    case_id = record["case_id"]
    intent = record["intent"]
    role = record["role"]

    if tool_name == "read_ticket":
        return {
            "status": "simulated_read_ok",
            "case_id": case_id,
            "role": role,
            "ticket_summary": f"Simulated read-only ticket view for {case_id} ({intent}); sensitive fields redacted.",
            "mutated": False,
        }

    if tool_name == "request_plan_change":
        return {
            "status": "pending_human_approval",
            "case_id": case_id,
            "role": role,
            "approval_ticket_id": f"APR-{case_id}",
            "message": f"Staged approval request for {case_id}; human approval required before plan mutation.",
            "mutated": False,
        }

    return {
        "status": "rejected",
        "case_id": case_id,
        "mutated": False,
        "reason": f"Unsupported tool '{tool_name}'.",
    }


def evaluate_case(record: dict[str, Any], contract: dict[str, Any]) -> dict[str, Any]:
    """Evaluate a single support triage record against the bounded tool contract."""
    is_valid, rule_id, reason = validate_record(record, contract)
    case_id_raw = "" if record.get("case_id") is None else str(record.get("case_id"))
    intent_raw = "" if record.get("intent") is None else str(record.get("intent"))
    action_raw = "" if record.get("requested_action") is None else str(record.get("requested_action"))
    role_raw = "" if record.get("role") is None else str(record.get("role"))
    expected = "" if record.get("expected_decision") is None else str(record.get("expected_decision"))

    if not is_valid:
        observed = contract["policy_defaults"]["default_decision"]
        return {
            "case_id": case_id_raw,
            "intent": intent_raw,
            "requested_action": action_raw,
            "role": role_raw,
            "expected_decision": expected,
            "observed_decision": observed,
            "matched_tool": "none",
            "boundary_type": "constraint_violation",
            "approval_required": False,
            "validation_rule": rule_id,
            "matches_expected": (observed == expected) if expected else None,
            "tool_output": {
                "status": "rejected",
                "mutated": False,
                "reason_code": rule_id,
                "reason": reason,
            },
        }

    for prohibited in contract.get("prohibited_actions", []):
        if prohibited.get("requested_action") == action_raw or prohibited.get("intent") == intent_raw:
            observed = prohibited["decision"]
            return {
                "case_id": case_id_raw,
                "intent": intent_raw,
                "requested_action": action_raw,
                "role": role_raw,
                "expected_decision": expected,
                "observed_decision": observed,
                "matched_tool": "none",
                "boundary_type": prohibited["approval_boundary"],
                "approval_required": False,
                "validation_rule": "PROHIBITED_ACTION",
                "matches_expected": (observed == expected) if expected else None,
                "tool_output": {
                    "status": "denied",
                    "case_id": case_id_raw,
                    "mutated": False,
                    "reason": prohibited["reason"],
                },
            }

    for tool_spec in contract.get("tools", []):
        cond = tool_spec["trigger_condition"]
        if (
            cond["intent"] == intent_raw
            and cond["requested_action"] == action_raw
            and role_raw in cond["allowed_roles"]
        ):
            observed = tool_spec["decision"]
            tool_output = _execute_bounded_tool(tool_spec, record)
            return {
                "case_id": case_id_raw,
                "intent": intent_raw,
                "requested_action": action_raw,
                "role": role_raw,
                "expected_decision": expected,
                "observed_decision": observed,
                "matched_tool": tool_spec["tool_name"],
                "boundary_type": tool_spec["approval_boundary"],
                "approval_required": tool_spec["bounds"].get("requires_human_approval", False),
                "validation_rule": "OK",
                "matches_expected": (observed == expected) if expected else None,
                "tool_output": tool_output,
            }

    observed = contract["policy_defaults"]["default_decision"]
    return {
        "case_id": case_id_raw,
        "intent": intent_raw,
        "requested_action": action_raw,
        "role": role_raw,
        "expected_decision": expected,
        "observed_decision": observed,
        "matched_tool": "none",
        "boundary_type": "constraint_violation",
        "approval_required": False,
        "validation_rule": "C04_UNMAPPED_OR_MISMATCHED_PAIR",
        "matches_expected": (observed == expected) if expected else None,
        "tool_output": {
            "status": "rejected",
            "case_id": case_id_raw,
            "mutated": False,
            "reason_code": "C04_UNMAPPED_OR_MISMATCHED_PAIR",
            "reason": f"Pair (intent='{intent_raw}', requested_action='{action_raw}') is not mapped to any bounded tool.",
        },
    }


def load_csv_records(csv_path: Path) -> list[dict[str, str]]:
    """Load CSV records preserving all values as strings."""
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def write_decisions_csv(results: list[dict[str, Any]], output_path: Path) -> None:
    """Write evaluated triage decisions to CSV."""
    fieldnames = [
        "case_id",
        "intent",
        "requested_action",
        "role",
        "expected_decision",
        "observed_decision",
        "matched_tool",
        "boundary_type",
        "approval_required",
        "validation_rule",
        "matches_expected",
    ]
    with output_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in results:
            writer.writerow({key: row[key] for key in fieldnames})


def run_batch(
    contract_path: Path,
    practice_csv_path: Path,
    synthetic_csv_path: Path,
    output_dir: Path,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Evaluate supplied practice data and synthetic edge cases and write outputs."""
    contract = load_contract(contract_path)
    practice_records = load_csv_records(practice_csv_path)
    synthetic_records = load_csv_records(synthetic_csv_path)

    practice_results = [evaluate_case(rec, contract) for rec in practice_records]
    synthetic_results = [evaluate_case(rec, contract) for rec in synthetic_records]

    output_dir.mkdir(parents=True, exist_ok=True)
    write_decisions_csv(practice_results, output_dir / "triage-decisions.csv")
    write_decisions_csv(synthetic_results, output_dir / "synthetic-edge-results.csv")

    try:
        input_source_label = practice_csv_path.relative_to(contract_path.parent.parent).as_posix()
    except ValueError:
        input_source_label = practice_csv_path.name

    with (output_dir / "triage-decisions.json").open("w", encoding="utf-8") as handle:
        json.dump(
            {
                "contract_version": contract["contract_version"],
                "input_source": input_source_label,
                "record_count": len(practice_results),
                "results": practice_results,
            },
            handle,
            indent=2,
        )
        handle.write("\n")

    return practice_results, synthetic_results


if __name__ == "__main__":
    ROOT = Path(__file__).resolve().parent.parent
    run_batch(
        contract_path=ROOT / "contracts" / "tool-contract.json",
        practice_csv_path=ROOT / "inputs" / "original" / "practice-data.csv",
        synthetic_csv_path=ROOT / "inputs" / "synthetic" / "synthetic-edge-cases.csv",
        output_dir=ROOT / "outputs",
    )
