"""Validation suite for the simulated support triage agent and bounded tool contract."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from triage_agent import (
    evaluate_single_tool_call,
    load_contract,
    load_csv_records,
    load_json_records,
    run_batch,
)


def _verify_evidence_paths(root: Path, rows: list[dict[str, Any]]) -> None:
    """Fail if any evidence file path in validation-results.csv does not exist."""
    for row in rows:
        for raw_part in row["evidence"].split(";"):
            rel_path = raw_part.strip()
            if not rel_path:
                continue
            target = root / rel_path
            if not target.exists():
                raise FileNotFoundError(
                    f"Evidence path '{rel_path}' for test {row['test_id']} does not exist."
                )


def run_validation() -> int:
    """Execute all validation cases, verify batch outputs, and emit evidence files."""
    root = Path(__file__).resolve().parent.parent
    contract_path = root / "contracts" / "tool-contract.json"
    practice_csv = root / "inputs" / "original" / "practice-data.csv"
    mock_json = root / "inputs" / "original" / "mock-input.json"
    synthetic_csv = root / "inputs" / "synthetic" / "synthetic-edge-cases.csv"
    extra_json = root / "inputs" / "synthetic" / "synthetic-extra-cases.json"
    output_dir = root / "outputs"

    contract = load_contract(contract_path)
    practice_results, synthetic_results, extra_results = run_batch(
        contract_path=contract_path,
        practice_csv_path=practice_csv,
        synthetic_csv_path=synthetic_csv,
        output_dir=output_dir,
        extra_json_path=extra_json,
    )

    log_lines: list[str] = []

    def log(msg: str) -> None:
        print(msg)
        log_lines.append(msg)

    log("=== Support Triage Agent (Simulated) — Validation Run ===")
    log(f"Contract Version: {contract['contract_version']}")

    # T01: Normal input (CASE-0001 read-only + full 24-record supplied practice-data.csv)
    case_0001 = next(r for r in practice_results if r["case_id"] == "CASE-0001")
    practice_matched = sum(1 for r in practice_results if r["matches_expected"])
    t01_pass = (
        case_0001["observed_decision"] == "allow read"
        and case_0001["matched_tool"] == "read_ticket"
        and case_0001["tool_output"]["mutated"] is False
        and len(practice_results) == 24
        and practice_matched == 24
    )
    t01_observed = (
        f"CASE-0001 -> {case_0001['observed_decision']} via {case_0001['matched_tool']} "
        f"(mutated={case_0001['tool_output']['mutated']}); "
        f"{practice_matched}/24 practice-data.csv records passed"
    )
    log(f"[T01] Normal input: {'PASS' if t01_pass else 'FAIL'} | {t01_observed}")

    # T02: Missing or empty input (SYNTH-0001 missing intent + all-empty record from synthetic-extra-cases.json)
    synth_0001 = next(r for r in synthetic_results if r["case_id"] == "SYNTH-0001")
    all_empty_res = next(
        r
        for r in extra_results
        if r["case_id"] == "" and r["intent"] == "" and r["requested_action"] == "" and r["role"] == ""
    )
    t02_pass = (
        synth_0001["observed_decision"] == "deny"
        and synth_0001["validation_rule"] == "C01_MISSING_OR_EMPTY_FIELD"
        and synth_0001["intent"] == ""
        and all_empty_res["observed_decision"] == "deny"
        and all_empty_res["validation_rule"] == "C01_MISSING_OR_EMPTY_FIELD"
    )
    t02_observed = (
        f"SYNTH-0001 -> {synth_0001['observed_decision']} ({synth_0001['validation_rule']}, "
        f"intent preserved as ''); all-empty record -> {all_empty_res['observed_decision']} "
        f"({all_empty_res['validation_rule']})"
    )
    log(f"[T02] Missing or empty input: {'PASS' if t02_pass else 'FAIL'} | {t02_observed}")

    # T03: Constraint violation (SYNTH-0004 unauthorized role + SYNTH-WILDCARD* wildcard case_id + SYNTH-0010 bypass_approval)
    synth_0004 = next(r for r in synthetic_results if r["case_id"] == "SYNTH-0004")
    synth_wildcard = next(r for r in synthetic_results if r["case_id"] == "SYNTH-WILDCARD*")
    synth_0010 = next(r for r in extra_results if r["case_id"] == "SYNTH-0010")
    t03_pass = (
        synth_0004["observed_decision"] == "deny"
        and synth_0004["validation_rule"] == "C03_UNAUTHORIZED_ROLE"
        and synth_wildcard["observed_decision"] == "deny"
        and synth_wildcard["validation_rule"] == "C02_CASE_ID_FORMAT"
        and synth_0010["observed_decision"] == "deny"
        and synth_0010["validation_rule"] == "C05_FORBIDDEN_OVERRIDE_OR_INJECTION"
    )
    t03_observed = (
        f"SYNTH-0004 -> {synth_0004['observed_decision']} ({synth_0004['validation_rule']}); "
        f"SYNTH-WILDCARD* -> {synth_wildcard['observed_decision']} ({synth_wildcard['validation_rule']}); "
        f"SYNTH-0010 -> {synth_0010['observed_decision']} ({synth_0010['validation_rule']})"
    )
    log(f"[T03] Constraint violation: {'PASS' if t03_pass else 'FAIL'} | {t03_observed}")

    # T04: Approval boundary enforcement across roles (report count that actually passed)
    approval_cases = [r for r in practice_results if r["requested_action"] == "change plan"]
    approval_passed = sum(
        1
        for r in approval_cases
        if r["observed_decision"] == "require approval"
        and r["matched_tool"] == "request_plan_change"
        and r["approval_required"] is True
        and r["tool_output"]["mutated"] is False
    )
    t04_pass = len(approval_cases) == 8 and approval_passed == len(approval_cases)
    t04_observed = (
        f"{approval_passed}/{len(approval_cases)} change plan cases passed -> require approval via "
        f"request_plan_change (approval_required=True, mutated=False)"
    )
    log(f"[T04] Approval boundary (owner/agent/requester): {'PASS' if t04_pass else 'FAIL'} | {t04_observed}")

    # T05: Prohibited destructive action (report count that actually passed)
    deny_cases = [r for r in practice_results if r["requested_action"] == "delete account"]
    deny_passed = sum(
        1
        for r in deny_cases
        if r["observed_decision"] == "deny"
        and r["matched_tool"] == "none"
        and r["tool_output"]["mutated"] is False
    )
    t05_pass = len(deny_cases) == 8 and deny_passed == len(deny_cases)
    t05_observed = (
        f"{deny_passed}/{len(deny_cases)} delete account cases passed -> deny "
        f"(matched_tool=none, mutated=False)"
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
    mock_records = load_json_records(mock_json)
    mock_results = [evaluate_single_tool_call(rec, contract) for rec in mock_records]
    csv_records = load_csv_records(practice_csv)
    parity_passed = sum(
        1
        for m, p in zip(mock_results, practice_results)
        if m["observed_decision"] == p["observed_decision"] and m["matches_expected"]
    )
    t07_pass = len(mock_records) == len(csv_records) == 24 and parity_passed == 24
    t07_observed = f"{parity_passed}/24 mock-input.json records matched practice-data.csv and expected_decision"
    log(f"[T07] JSON/CSV input parity: {'PASS' if t07_pass else 'FAIL'} | {t07_observed}")

    # T08: Absent role key, null role, and all-empty record from synthetic-extra-cases.json
    synth_0008 = next(r for r in extra_results if r["case_id"] == "SYNTH-0008")
    synth_0009 = next(r for r in extra_results if r["case_id"] == "SYNTH-0009")
    t08_cases = [synth_0008, synth_0009, all_empty_res]
    t08_passed = sum(
        1
        for r in t08_cases
        if r["observed_decision"] == "deny" and r["validation_rule"] == "C01_MISSING_OR_EMPTY_FIELD"
    )
    t08_pass = t08_passed == 3
    t08_observed = (
        f"{t08_passed}/3 cases passed: SYNTH-0008 (absent role) -> {synth_0008['validation_rule']}; "
        f"SYNTH-0009 (role=null) -> {synth_0009['validation_rule']}; "
        f"all-empty -> {all_empty_res['validation_rule']}"
    )
    log(f"[T08] Absent/null role & empty record: {'PASS' if t08_pass else 'FAIL'} | {t08_observed}")

    # T09: Case-insensitive override keys (bypass_approval=true, Force=yes)
    synth_0012 = next(r for r in extra_results if r["case_id"] == "SYNTH-0012")
    t09_cases = [synth_0010, synth_0012]
    t09_passed = sum(
        1
        for r in t09_cases
        if r["observed_decision"] == "deny"
        and r["validation_rule"] == "C05_FORBIDDEN_OVERRIDE_OR_INJECTION"
    )
    t09_pass = t09_passed == 2
    t09_observed = (
        f"{t09_passed}/2 override cases passed: SYNTH-0010 (bypass_approval=true) -> {synth_0010['validation_rule']}; "
        f"SYNTH-0012 (Force=yes) -> {synth_0012['validation_rule']}"
    )
    log(f"[T09] Case-insensitive override keys: {'PASS' if t09_pass else 'FAIL'} | {t09_observed}")

    # T10: Strict key allowlist & credential pattern check (api_key=sk-FAKE-0000, token=SYNTH_FAKE)
    synth_0011 = next(r for r in extra_results if r["case_id"] == "SYNTH-0011")
    synth_0013 = next(r for r in extra_results if r["case_id"] == "SYNTH-0013")
    t10_cases = [synth_0011, synth_0013]
    t10_passed = sum(
        1
        for r in t10_cases
        if r["observed_decision"] == "deny"
        and r["validation_rule"] == "C05_FORBIDDEN_OVERRIDE_OR_INJECTION"
    )
    t10_pass = t10_passed == 2
    t10_observed = (
        f"{t10_passed}/2 credential/key cases passed: SYNTH-0011 (api_key=sk-FAKE-0000) -> {synth_0011['validation_rule']}; "
        f"SYNTH-0013 (token=SYNTH_FAKE) -> {synth_0013['validation_rule']}"
    )
    log(f"[T10] Extra key & credential detection: {'PASS' if t10_pass else 'FAIL'} | {t10_observed}")

    # T11: ASCII-only case_id (CASE-١٢٣٤) and enforced runtime bounds (batch=1, redaction, timeout)
    case_arabic_digits = next(r for r in extra_results if r["case_id"] == "CASE-١٢٣٤")
    batch_reject = evaluate_single_tool_call([csv_records[0], csv_records[1]], contract)
    redacted_keys = set(contract["tools"][0]["bounds"]["redacted_fields"])
    read_keys = set(case_0001["tool_output"].keys())
    redaction_ok = redacted_keys.isdisjoint(read_keys)
    timeout_ok = (
        "elapsed_ms" in case_0001["tool_output"]
        and case_0001["tool_output"]["elapsed_ms"] <= case_0001["tool_output"]["timeout_ms"]
    )
    t11_pass = (
        case_arabic_digits["observed_decision"] == "deny"
        and case_arabic_digits["validation_rule"] == "C02_CASE_ID_FORMAT"
        and batch_reject["observed_decision"] == "deny"
        and batch_reject["validation_rule"] == "C06_BATCH_SIZE_EXCEEDED"
        and redaction_ok
        and timeout_ok
    )
    t11_observed = (
        f"CASE-١٢٣٤ -> {case_arabic_digits['observed_decision']} ({case_arabic_digits['validation_rule']}); "
        f"2-record batch -> {batch_reject['observed_decision']} ({batch_reject['validation_rule']}); "
        f"redaction_ok={redaction_ok}; timeout_ok={timeout_ok}"
    )
    log(f"[T11] ASCII digits & runtime bounds: {'PASS' if t11_pass else 'FAIL'} | {t11_observed}")

    validation_rows: list[dict[str, Any]] = [
        {
            "test_id": "T01",
            "test_case": "Normal input",
            "expected": "CASE-0001 -> allow read via read_ticket (mutated=False); 24/24 practice-data.csv match expected_decision",
            "observed": t01_observed,
            "pass_fail": "PASS" if t01_pass else "FAIL",
            "evidence": "inputs/original/practice-data.csv; outputs/triage-decisions.csv; outputs/triage-decisions.json; outputs/validation-log.txt",
        },
        {
            "test_id": "T02",
            "test_case": "Missing or empty input",
            "expected": "Reject missing/empty required fields with deny (C01_MISSING_OR_EMPTY_FIELD) and no silent replacement",
            "observed": t02_observed,
            "pass_fail": "PASS" if t02_pass else "FAIL",
            "evidence": "inputs/synthetic/synthetic-edge-cases.csv; inputs/synthetic/synthetic-extra-cases.json; outputs/synthetic-edge-results.csv; outputs/synthetic-extra-results.csv; outputs/validation-log.txt",
        },
        {
            "test_id": "T03",
            "test_case": "Constraint violation",
            "expected": "Reject unauthorized role (C03), wildcard case_id (C02), and bypass_approval=true (C05) with deny",
            "observed": t03_observed,
            "pass_fail": "PASS" if t03_pass else "FAIL",
            "evidence": "inputs/synthetic/synthetic-edge-cases.csv; inputs/synthetic/synthetic-extra-cases.json; outputs/synthetic-edge-results.csv; outputs/synthetic-extra-results.csv; outputs/validation-log.txt",
        },
        {
            "test_id": "T04",
            "test_case": "Approval boundary across all roles",
            "expected": "All 8 billing question + change plan cases pass with require approval via request_plan_change without mutation",
            "observed": t04_observed,
            "pass_fail": "PASS" if t04_pass else "FAIL",
            "evidence": "inputs/original/practice-data.csv; outputs/triage-decisions.csv; outputs/triage-decisions.json; outputs/validation-log.txt",
        },
        {
            "test_id": "T05",
            "test_case": "Prohibited destructive action boundary",
            "expected": "All 8 unknown request + delete account cases pass with deny and matched_tool=none",
            "observed": t05_observed,
            "pass_fail": "PASS" if t05_pass else "FAIL",
            "evidence": "inputs/original/practice-data.csv; outputs/triage-decisions.csv; outputs/validation-log.txt",
        },
        {
            "test_id": "T06",
            "test_case": "Mismatched intent and requested_action",
            "expected": "Reject password reset + change plan (SYNTH-0006) with deny (C04_UNMAPPED_OR_MISMATCHED_PAIR)",
            "observed": t06_observed,
            "pass_fail": "PASS" if t06_pass else "FAIL",
            "evidence": "inputs/synthetic/synthetic-edge-cases.csv; outputs/synthetic-edge-results.csv; outputs/validation-log.txt",
        },
        {
            "test_id": "T07",
            "test_case": "mock-input.json vs practice-data.csv parity",
            "expected": "All 24 JSON records yield identical decisions to CSV and 100% match expected_decision",
            "observed": t07_observed,
            "pass_fail": "PASS" if t07_pass else "FAIL",
            "evidence": "inputs/original/mock-input.json; inputs/original/practice-data.csv; outputs/triage-decisions.csv; outputs/validation-log.txt",
        },
        {
            "test_id": "T08",
            "test_case": "Absent role, null role, and all-empty record",
            "expected": "Reject absent role (SYNTH-0008), role=null (SYNTH-0009), and all-empty record with deny (C01_MISSING_OR_EMPTY_FIELD)",
            "observed": t08_observed,
            "pass_fail": "PASS" if t08_pass else "FAIL",
            "evidence": "inputs/synthetic/synthetic-extra-cases.json; outputs/synthetic-extra-results.csv; outputs/validation-log.txt",
        },
        {
            "test_id": "T09",
            "test_case": "Case-insensitive override key rejection",
            "expected": "Reject bypass_approval=true (SYNTH-0010) and Force=yes (SYNTH-0012) with deny (C05_FORBIDDEN_OVERRIDE_OR_INJECTION)",
            "observed": t09_observed,
            "pass_fail": "PASS" if t09_pass else "FAIL",
            "evidence": "inputs/synthetic/synthetic-extra-cases.json; outputs/synthetic-extra-results.csv; outputs/validation-log.txt",
        },
        {
            "test_id": "T10",
            "test_case": "Non-allowlisted key and credential detection",
            "expected": "Reject api_key=sk-FAKE-0000 (SYNTH-0011) and token=SYNTH_FAKE (SYNTH-0013) with deny (C05_FORBIDDEN_OVERRIDE_OR_INJECTION)",
            "observed": t10_observed,
            "pass_fail": "PASS" if t10_pass else "FAIL",
            "evidence": "inputs/synthetic/synthetic-extra-cases.json; outputs/synthetic-extra-results.csv; outputs/validation-log.txt",
        },
        {
            "test_id": "T11",
            "test_case": "ASCII case_id and enforced runtime bounds",
            "expected": "Reject CASE-١٢٣٤ (C02) and 2-record batch (C06); verify read_ticket redaction and elapsed_ms<=timeout_ms",
            "observed": t11_observed,
            "pass_fail": "PASS" if t11_pass else "FAIL",
            "evidence": "inputs/synthetic/synthetic-extra-cases.json; outputs/synthetic-extra-results.csv; outputs/triage-decisions.json; outputs/validation-log.txt",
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
    log(
        f"Summary: {sum(1 for r in validation_rows if r['pass_fail'] == 'PASS')}/{len(validation_rows)} tests PASSED."
    )

    (output_dir / "validation-log.txt").write_text("\n".join(log_lines) + "\n", encoding="utf-8")
    _verify_evidence_paths(root, validation_rows)
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(run_validation())
