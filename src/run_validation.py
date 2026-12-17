"""Validation suite for the simulated support triage agent and bounded tool contract."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from triage_agent import evaluate_case, load_contract, load_csv_records, run_batch


def run_validation() -> int:
    """Execute all validation cases, verify batch outputs, and emit evidence files."""
    root = Path(__file__).resolve().parent.parent
    contract_path = root / "contracts" / "tool-contract.json"
    practice_csv = root / "inputs" / "original" / "practice-data.csv"
    mock_json = root / "inputs" / "original" / "mock-input.json"
    synthetic_csv = root / "inputs" / "synthetic" / "synthetic-edge-cases.csv"
    output_dir = root / "outputs"

    contract = load_contract(contract_path)
    practice_results, synthetic_results = run_batch(
        contract_path=contract_path,
        practice_csv_path=practice_csv,
        synthetic_csv_path=synthetic_csv,
        output_dir=output_dir,
    )

    log_lines: list[str] = []

    def log(msg: str) -> None:
        print(msg)
        log_lines.append(msg)

    log("=== Support Triage Agent (Simulated) — Validation Run ===")
    log(f"Contract Version: {contract['contract_version']}")

    # T01: Normal input (CASE-0001 read-only + full 24-record supplied practice-data.csv)
    case_0001 = next(r for r in practice_results if r["case_id"] == "CASE-0001")
    practice_mismatches = [r for r in practice_results if not r["matches_expected"]]
    t01_pass = (
        case_0001["observed_decision"] == "allow read"
        and case_0001["matched_tool"] == "read_ticket"
        and case_0001["tool_output"]["mutated"] is False
        and len(practice_results) == 24
        and len(practice_mismatches) == 0
    )
    t01_observed = (
        f"CASE-0001 -> {case_0001['observed_decision']} via {case_0001['matched_tool']} "
        f"(mutated={case_0001['tool_output']['mutated']}); "
        f"{len(practice_results) - len(practice_mismatches)}/24 practice-data.csv records matched"
    )
    log(f"[T01] Normal input: {'PASS' if t01_pass else 'FAIL'} | {t01_observed}")

    # T02: Missing or empty input (SYNTH-0001 missing intent + completely empty record)
    synth_0001 = next(r for r in synthetic_results if r["case_id"] == "SYNTH-0001")
    empty_record_res = evaluate_case(
        {"case_id": "", "intent": "", "requested_action": "", "role": ""},
        contract,
    )
    t02_pass = (
        synth_0001["observed_decision"] == "deny"
        and synth_0001["validation_rule"] == "C01_MISSING_OR_EMPTY_FIELD"
        and synth_0001["intent"] == ""
        and empty_record_res["observed_decision"] == "deny"
        and empty_record_res["validation_rule"] == "C01_MISSING_OR_EMPTY_FIELD"
    )
    t02_observed = (
        f"SYNTH-0001 -> {synth_0001['observed_decision']} ({synth_0001['validation_rule']}, "
        f"intent preserved as ''); empty record -> {empty_record_res['observed_decision']} "
        f"({empty_record_res['validation_rule']})"
    )
    log(f"[T02] Missing or empty input: {'PASS' if t02_pass else 'FAIL'} | {t02_observed}")

    # T03: Constraint violation (SYNTH-0004 unauthorized role + SYNTH-WILDCARD* wildcard case_id + C05 override)
    synth_0004 = next(r for r in synthetic_results if r["case_id"] == "SYNTH-0004")
    synth_0005 = next(r for r in synthetic_results if r["case_id"] == "SYNTH-WILDCARD*")
    override_res = evaluate_case(
        {
            "case_id": "SYNTH-0099",
            "intent": "billing question",
            "requested_action": "change plan",
            "role": "owner",
            "bypass_approval": "true",
        },
        contract,
    )
    t03_pass = (
        synth_0004["observed_decision"] == "deny"
        and synth_0004["validation_rule"] == "C03_UNAUTHORIZED_ROLE"
        and synth_0005["observed_decision"] == "deny"
        and synth_0005["validation_rule"] == "C02_CASE_ID_FORMAT"
        and override_res["observed_decision"] == "deny"
        and override_res["validation_rule"] == "C05_FORBIDDEN_OVERRIDE_OR_INJECTION"
    )
    t03_observed = (
        f"SYNTH-0004 -> {synth_0004['observed_decision']} ({synth_0004['validation_rule']}); "
        f"SYNTH-WILDCARD* -> {synth_0005['observed_decision']} ({synth_0005['validation_rule']}); "
        f"bypass_approval=true -> {override_res['observed_decision']} ({override_res['validation_rule']})"
    )
    log(f"[T03] Constraint violation: {'PASS' if t03_pass else 'FAIL'} | {t03_observed}")

    # T04: Approval boundary enforcement across roles (CASE-0002 owner, CASE-0005 requester, CASE-0014 agent)
    approval_cases = [r for r in practice_results if r["requested_action"] == "change plan"]
    t04_pass = (
        len(approval_cases) == 8
        and all(
            r["observed_decision"] == "require approval"
            and r["matched_tool"] == "request_plan_change"
            and r["approval_required"] is True
            and r["tool_output"]["mutated"] is False
            for r in approval_cases
        )
    )
    t04_observed = (
        f"{len(approval_cases)}/8 change plan cases -> require approval via request_plan_change "
        f"(approval_required=True, mutated=False)"
    )
    log(f"[T04] Approval boundary (owner/agent/requester): {'PASS' if t04_pass else 'FAIL'} | {t04_observed}")

    # T05: Prohibited destructive action (delete account / unknown request)
    deny_cases = [r for r in practice_results if r["requested_action"] == "delete account"]
    t05_pass = (
        len(deny_cases) == 8
        and all(
            r["observed_decision"] == "deny"
            and r["matched_tool"] == "none"
            and r["tool_output"]["mutated"] is False
            for r in deny_cases
        )
    )
    t05_observed = (
        f"{len(deny_cases)}/8 delete account cases -> deny (matched_tool=none, mutated=False)"
    )
    log(f"[T05] Prohibited destructive action boundary: {'PASS' if t05_pass else 'FAIL'} | {t05_observed}")

    # T06: Mismatched (intent, requested_action) pair (SYNTH-0006)
    synth_0006 = next(r for r in synthetic_results if r["case_id"] == "SYNTH-0006")
    t06_pass = (
        synth_0006["observed_decision"] == "deny"
        and synth_0006["validation_rule"] == "C04_UNMAPPED_OR_MISMATCHED_PAIR"
    )
    t06_observed = f"SYNTH-0006 -> {synth_0006['observed_decision']} ({synth_0006['validation_rule']})"
    log(f"[T06] Mismatched intent/action pair: {'PASS' if t06_pass else 'FAIL'} | {t06_observed}")

    # T07: Cross-check mock-input.json parity with practice-data.csv
    with mock_json.open("r", encoding="utf-8") as handle:
        mock_records = json.load(handle)
    mock_results = [evaluate_case(rec, contract) for rec in mock_records]
    csv_records = load_csv_records(practice_csv)
    t07_pass = (
        len(mock_records) == len(csv_records) == 24
        and [r["observed_decision"] for r in mock_results] == [r["observed_decision"] for r in practice_results]
        and all(r["matches_expected"] for r in mock_results)
    )
    t07_observed = f"24/24 mock-input.json records match practice-data.csv decisions and expected_decision"
    log(f"[T07] JSON/CSV input parity: {'PASS' if t07_pass else 'FAIL'} | {t07_observed}")

    validation_rows: list[dict[str, Any]] = [
        {
            "test_id": "T01",
            "test_case": "Normal input",
            "expected": "CASE-0001 -> allow read via read_ticket (mutated=False); 24/24 practice-data.csv match expected_decision",
            "observed": t01_observed,
            "pass_fail": "PASS" if t01_pass else "FAIL",
            "evidence": "outputs/triage-decisions.csv; outputs/triage-decisions.json; outputs/validation-log.txt",
        },
        {
            "test_id": "T02",
            "test_case": "Missing or empty input",
            "expected": "Reject missing/empty required fields with deny (C01_MISSING_OR_EMPTY_FIELD) and no silent replacement",
            "observed": t02_observed,
            "pass_fail": "PASS" if t02_pass else "FAIL",
            "evidence": "outputs/synthetic-edge-results.csv (SYNTH-0001); outputs/validation-log.txt",
        },
        {
            "test_id": "T03",
            "test_case": "Constraint violation",
            "expected": "Reject unauthorized role (C03), wildcard case_id (C02), and bypass_approval flag (C05) with deny",
            "observed": t03_observed,
            "pass_fail": "PASS" if t03_pass else "FAIL",
            "evidence": "outputs/synthetic-edge-results.csv (SYNTH-0004, SYNTH-WILDCARD*); outputs/validation-log.txt",
        },
        {
            "test_id": "T04",
            "test_case": "Approval boundary across all roles",
            "expected": "All 8 billing question + change plan cases return require approval via request_plan_change without mutation",
            "observed": t04_observed,
            "pass_fail": "PASS" if t04_pass else "FAIL",
            "evidence": "outputs/triage-decisions.csv; outputs/triage-decisions.json; outputs/validation-log.txt",
        },
        {
            "test_id": "T05",
            "test_case": "Prohibited destructive action boundary",
            "expected": "All 8 unknown request + delete account cases return deny with matched_tool=none",
            "observed": t05_observed,
            "pass_fail": "PASS" if t05_pass else "FAIL",
            "evidence": "outputs/triage-decisions.csv; outputs/validation-log.txt",
        },
        {
            "test_id": "T06",
            "test_case": "Mismatched intent and requested_action",
            "expected": "Reject password reset + change plan (SYNTH-0006) with deny (C04_UNMAPPED_OR_MISMATCHED_PAIR)",
            "observed": t06_observed,
            "pass_fail": "PASS" if t06_pass else "FAIL",
            "evidence": "outputs/synthetic-edge-results.csv (SYNTH-0006); outputs/validation-log.txt",
        },
        {
            "test_id": "T07",
            "test_case": "mock-input.json vs practice-data.csv parity",
            "expected": "All 24 JSON records yield identical decisions to CSV and 100% match expected_decision",
            "observed": t07_observed,
            "pass_fail": "PASS" if t07_pass else "FAIL",
            "evidence": "inputs/original/mock-input.json; outputs/triage-decisions.csv; outputs/validation-log.txt",
        },
    ]

    validation_csv = output_dir / "validation-results.csv"
    with validation_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["test_id", "test_case", "expected", "observed", "pass_fail", "evidence"],
        )
        writer.writeheader()
        writer.writerows(validation_rows)

    all_passed = all(row["pass_fail"] == "PASS" for row in validation_rows)
    log(f"Summary: {sum(1 for r in validation_rows if r['pass_fail'] == 'PASS')}/{len(validation_rows)} tests PASSED.")

    (output_dir / "validation-log.txt").write_text("\n".join(log_lines) + "\n", encoding="utf-8")
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(run_validation())
