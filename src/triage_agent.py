"""Simulated support triage agent enforcing a bounded tool contract."""

from __future__ import annotations

import csv
import json
import re
import time
from pathlib import Path
from typing import Any

ALLOWED_INPUT_KEYS = frozenset(
    {"case_id", "intent", "requested_action", "role", "expected_decision"}
)
FORBIDDEN_OVERRIDE_KEYS = frozenset(
    {"bypass_approval", "force", "skip_validation", "admin_override"}
)
CREDENTIAL_VALUE_PATTERN = re.compile(
    r"(sk-|api_key|token=|password=|secret=)", re.IGNORECASE
)


def load_contract(contract_path: Path) -> dict[str, Any]:
    """Load the JSON bounded tool contract from disk."""
    with contract_path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _is_missing_text(value: Any) -> bool:
    """Return True when a required field is missing, non-string, or blank."""
    return value is None or not isinstance(value, str) or value.strip() == ""


def redact_output(payload: dict[str, Any], redacted_fields: list[str]) -> dict[str, Any]:
    """Remove any declared sensitive keys from simulated read_ticket output."""
    blocked = {field.strip().lower() for field in redacted_fields}
    return {
        key: value
        for key, value in payload.items()
        if str(key).strip().lower() not in blocked
    }


def enforce_batch_size_bound(
    payload: dict[str, Any] | list[dict[str, Any]],
    contract: dict[str, Any],
) -> tuple[bool, str, dict[str, Any] | None]:
    """Enforce max_batch_size_per_tool_call == 1 and reject multi-record calls."""
    max_batch = contract["policy_defaults"]["max_batch_size_per_tool_call"]
    if max_batch != 1:
        return (
            False,
            f"Contract max_batch_size_per_tool_call must equal 1 (got {max_batch}).",
            None,
        )

    if isinstance(payload, list):
        if len(payload) > max_batch:
            return (
                False,
                f"Batch of {len(payload)} records exceeds max_batch_size_per_tool_call={max_batch}.",
                None,
            )
        if len(payload) == 0:
            return (False, "Empty record list passed to single tool call.", None)
        return (True, "OK", payload[0])

    if not isinstance(payload, dict):
        return (False, "Tool call input must be a single record dictionary.", None)

    return (True, "OK", payload)


def validate_record(record: dict[str, Any], contract: dict[str, Any]) -> tuple[bool, str, str]:
    """Validate an input triage record without silently replacing missing values."""
    if not isinstance(record, dict):
        return (
            False,
            "C01_MISSING_OR_EMPTY_FIELD",
            "Input record must be a JSON/CSV object.",
        )

    for raw_key in record.keys():
        normalized_key = str(raw_key).strip().lower()
        if normalized_key in FORBIDDEN_OVERRIDE_KEYS:
            return (
                False,
                "C05_FORBIDDEN_OVERRIDE_OR_INJECTION",
                f"Forbidden override parameter '{raw_key}' is not permitted.",
            )

    allowed_keys = set(
        contract["input_schema"].get("allowed_keys", sorted(ALLOWED_INPUT_KEYS))
    )
    for raw_key in record.keys():
        if raw_key not in allowed_keys:
            return (
                False,
                "C05_FORBIDDEN_OVERRIDE_OR_INJECTION",
                f"Input key '{raw_key}' is outside allowlisted keys {sorted(allowed_keys)}.",
            )

    for raw_key, raw_val in record.items():
        if isinstance(raw_val, str) and CREDENTIAL_VALUE_PATTERN.search(raw_val):
            return (
                False,
                "C05_FORBIDDEN_OVERRIDE_OR_INJECTION",
                f"Credential-like value detected in field '{raw_key}'.",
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
            f"Field 'case_id' value '{case_id}' violates ASCII pattern {case_pattern} or contains wildcards.",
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


def _execute_bounded_handler(
    handler_spec: dict[str, Any],
    record: dict[str, Any],
    simulated_delay_ms: float = 0.0,
) -> dict[str, Any]:
    """Simulate execution of an allowlisted read-only tool or approval escalation."""
    start = time.perf_counter()
    if simulated_delay_ms > 0:
        time.sleep(simulated_delay_ms / 1000.0)

    handler_name = handler_spec.get("tool_name") or handler_spec.get("escalation_name", "")
    case_id = record["case_id"]
    intent = record["intent"]
    role = record["role"]
    bounds = handler_spec.get("bounds", {})
    timeout_ms = int(bounds.get("timeout_ms", 1000))

    if handler_name == "read_ticket":
        raw_ticket = {
            "status": "simulated_read_ok",
            "case_id": case_id,
            "role": role,
            "ticket_summary": f"Simulated read-only ticket view for {case_id} ({intent}); sensitive fields redacted.",
            "mutated": False,
            # Simulated sensitive fields stripped by redact_output below
            "password": "SYNTHETIC_REDACTED",
            "api_key": "SYNTHETIC_REDACTED",
            "token": "SYNTHETIC_REDACTED",
            "secret": "SYNTHETIC_REDACTED",
            "email": "synthetic@example.invalid",
            "phone": "000-000-0000",
        }
        redacted_fields = bounds.get("redacted_fields", [])
        result = redact_output(raw_ticket, redacted_fields)
    elif handler_name == "request_plan_change":
        result = {
            "status": "pending_human_approval",
            "case_id": case_id,
            "role": role,
            "approval_ticket_id": f"APR-{case_id}",
            "message": f"Created one staged approval record for {case_id}; never changes billing state.",
            "mutated": False,
        }
    else:
        result = {
            "status": "rejected",
            "case_id": case_id,
            "mutated": False,
            "reason": f"Unsupported handler '{handler_name}'.",
        }

    elapsed_ms = int((time.perf_counter() - start) * 1000.0)
    result["elapsed_ms"] = elapsed_ms
    result["timeout_ms"] = timeout_ms

    if elapsed_ms > timeout_ms:
        return {
            "status": "timeout_exceeded",
            "case_id": case_id,
            "mutated": False,
            "elapsed_ms": elapsed_ms,
            "timeout_ms": timeout_ms,
            "reason": f"Handler '{handler_name}' exceeded timeout_ms={timeout_ms}.",
        }

    return result


def evaluate_single_tool_call(
    payload: dict[str, Any] | list[dict[str, Any]],
    contract: dict[str, Any],
) -> dict[str, Any]:
    """Enforce single-record batch bound before evaluating a triage call."""
    ok, reason, single_record = enforce_batch_size_bound(payload, contract)
    if not ok or single_record is None:
        return {
            "case_id": "",
            "intent": "",
            "requested_action": "",
            "role": "",
            "expected_decision": "",
            "observed_decision": contract["policy_defaults"]["default_decision"],
            "matched_tool": "none",
            "boundary_type": "constraint_violation",
            "approval_required": False,
            "validation_rule": "C06_BATCH_SIZE_EXCEEDED",
            "matches_expected": None,
            "tool_output": {
                "status": "rejected",
                "mutated": False,
                "reason_code": "C06_BATCH_SIZE_EXCEEDED",
                "reason": reason,
            },
        }
    return evaluate_case(single_record, contract)


def evaluate_case(record: dict[str, Any], contract: dict[str, Any]) -> dict[str, Any]:
    """Evaluate a single support triage record against the bounded tool contract."""
    is_valid, rule_id, reason = validate_record(record, contract)
    case_id_raw = "" if not isinstance(record, dict) or record.get("case_id") is None else str(record.get("case_id"))
    intent_raw = "" if not isinstance(record, dict) or record.get("intent") is None else str(record.get("intent"))
    action_raw = "" if not isinstance(record, dict) or record.get("requested_action") is None else str(record.get("requested_action"))
    role_raw = "" if not isinstance(record, dict) or record.get("role") is None else str(record.get("role"))
    expected = "" if not isinstance(record, dict) or record.get("expected_decision") is None else str(record.get("expected_decision"))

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

    handlers = contract.get("tools", []) + contract.get("approval_escalations", [])
    for handler_spec in handlers:
        cond = handler_spec["trigger_condition"]
        if (
            cond["intent"] == intent_raw
            and cond["requested_action"] == action_raw
            and role_raw in cond["allowed_roles"]
        ):
            tool_output = _execute_bounded_handler(handler_spec, record)
            if tool_output.get("status") == "timeout_exceeded":
                observed = contract["policy_defaults"]["default_decision"]
                return {
                    "case_id": case_id_raw,
                    "intent": intent_raw,
                    "requested_action": action_raw,
                    "role": role_raw,
                    "expected_decision": expected,
                    "observed_decision": observed,
                    "matched_tool": "none",
                    "boundary_type": "timeout_exceeded",
                    "approval_required": False,
                    "validation_rule": "TIMEOUT_EXCEEDED",
                    "matches_expected": (observed == expected) if expected else None,
                    "tool_output": tool_output,
                }
            observed = handler_spec["decision"]
            return {
                "case_id": case_id_raw,
                "intent": intent_raw,
                "requested_action": action_raw,
                "role": role_raw,
                "expected_decision": expected,
                "observed_decision": observed,
                "matched_tool": handler_spec.get("tool_name") or handler_spec.get("escalation_name"),
                "boundary_type": handler_spec["approval_boundary"],
                "approval_required": handler_spec["bounds"].get("requires_human_approval", False),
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
            "reason": f"Pair (intent='{intent_raw}', requested_action='{action_raw}') is not mapped to any bounded handler.",
        },
    }


def load_csv_records(csv_path: Path) -> list[dict[str, str]]:
    """Load CSV records preserving all values as strings."""
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def load_json_records(json_path: Path) -> list[dict[str, Any]]:
    """Load JSON array records from disk."""
    with json_path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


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
    extra_json_path: Path | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Evaluate supplied practice data and synthetic edge cases and write outputs."""
    contract = load_contract(contract_path)
    practice_records = load_csv_records(practice_csv_path)
    raw_synthetic_records = load_csv_records(synthetic_csv_path)
    # Strip documentation-only synthetic_notes column from CSV before strict input key validation
    synthetic_records = [
        {k: v for k, v in rec.items() if k != "synthetic_notes"}
        for rec in raw_synthetic_records
    ]

    practice_results = [evaluate_single_tool_call(rec, contract) for rec in practice_records]
    synthetic_results = [evaluate_single_tool_call(rec, contract) for rec in synthetic_records]
    extra_results: list[dict[str, Any]] = []

    output_dir.mkdir(parents=True, exist_ok=True)
    write_decisions_csv(practice_results, output_dir / "triage-decisions.csv")
    write_decisions_csv(synthetic_results, output_dir / "synthetic-edge-results.csv")

    if extra_json_path is not None:
        extra_records = load_json_records(extra_json_path)
        extra_results = [evaluate_single_tool_call(rec, contract) for rec in extra_records]
        write_decisions_csv(extra_results, output_dir / "synthetic-extra-results.csv")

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

    return practice_results, synthetic_results, extra_results


if __name__ == "__main__":
    ROOT = Path(__file__).resolve().parent.parent
    run_batch(
        contract_path=ROOT / "contracts" / "tool-contract.json",
        practice_csv_path=ROOT / "inputs" / "original" / "practice-data.csv",
        synthetic_csv_path=ROOT / "inputs" / "synthetic" / "synthetic-edge-cases.csv",
        output_dir=ROOT / "outputs",
        extra_json_path=ROOT / "inputs" / "synthetic" / "synthetic-extra-cases.json",
    )
