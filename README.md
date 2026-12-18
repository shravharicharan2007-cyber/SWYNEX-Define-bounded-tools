# Support Triage Agent (Simulated) — Bounded Tools & Approval Boundaries

This project implements a simulated support triage agent with an explicit **bounded tool contract**, strict **read-only vs. approval-escalation vs. hard-deny boundaries**, reproducible validation evidence, and documented assumptions and limitations. All inputs are fictional practice datasets or clearly labeled synthetic edge cases (`SYNTH-*` / `synthetic-extra-cases.json`).

---

## Scope note

`read_ticket` is the only read-only tool in this contract, and `request_plan_change` is the single documented exception because it writes one staged approval record (`APR-CASE-XXXX`) for human review and never changes billing state.

---

## 1. Original-to-Output Workflow

```text
inputs/original/practice-data.csv         (24 supplied fictional cases)
inputs/original/mock-input.json           (24 JSON parity cases)
inputs/synthetic/synthetic-edge-cases.csv (7 labeled SYNTH-* CSV cases)
inputs/synthetic/synthetic-extra-cases.json (8 synthetic JSON edge cases)
        │
        ▼
contracts/tool-contract.json              (Bounded tool schemas, bounds, & rules)
        │
        ▼
src/triage_agent.py                       (Validator, bounds enforcer, & router)
src/run_validation.py                     (Automated test & parity runner)
        │
        ▼
outputs/triage-decisions.csv              (24/24 evaluated practice records)
outputs/triage-decisions.json             (Structured decisions + simulated payloads)
outputs/synthetic-edge-results.csv        (7/7 synthetic CSV edge-case results)
outputs/synthetic-extra-results.csv       (8/8 synthetic JSON extra-case results)
outputs/validation-results.csv            (T01–T11 pass/fail table with evidence)
outputs/validation-log.txt                (Verbatim test runner log)
```

---

## 2. Deliverable Directory

| Deliverable | File | Purpose |
| :--- | :--- | :--- |
| **Tool Contract (JSON)** | [`contracts/tool-contract.json`](contracts/tool-contract.json) | Machine-readable contract defining allowlisted keys, `read_ticket`, `request_plan_change`, prohibited actions, and constraint rules `C01`–`C06`. |
| **Tool Contract (Docs)** | [`contracts/tool-contract.md`](contracts/tool-contract.md) | Human-readable specification matching the enforced contract bounds. |
| **Initial Work File** | [`outputs/initial-work-file.md`](outputs/initial-work-file.md) | Pre-execution inspection of `practice-data.csv` and recorded input assumptions. |
| **Original Inputs** | [`inputs/original/`](inputs/original/) | Unmodified copies of `practice-data.csv`, `data-dictionary.csv`, `mock-input.json`, and `validation-template.csv`. |
| **Synthetic Edge Inputs** | [`inputs/synthetic/synthetic-edge-cases.csv`](inputs/synthetic/synthetic-edge-cases.csv), [`inputs/synthetic/synthetic-extra-cases.json`](inputs/synthetic/synthetic-extra-cases.json) | Synthetic boundary cases for missing/null fields, override flags, non-allowlisted keys, credential strings, and non-ASCII `case_id` digits. |
| **Working Outputs** | [`outputs/triage-decisions.csv`](outputs/triage-decisions.csv), [`outputs/triage-decisions.json`](outputs/triage-decisions.json), [`outputs/synthetic-edge-results.csv`](outputs/synthetic-edge-results.csv), [`outputs/synthetic-extra-results.csv`](outputs/synthetic-extra-results.csv) | Recorded triage decisions, matched handlers, and non-mutating simulated payloads. |
| **Validation Evidence** | [`outputs/validation-results.csv`](outputs/validation-results.csv), [`outputs/validation-log.txt`](outputs/validation-log.txt) | Validation matrix (`T01`–`T11`) and verbatim execution log. |
| **Source Code** | [`src/triage_agent.py`](src/triage_agent.py), [`src/run_validation.py`](src/run_validation.py) | Python standard-library simulation and validation runner. |

---

## 3. Bounded Tools, Approval Escalation, & Enforced Guards

1. **`read_ticket` (`read_only` -> `allow read`)**
   - **Classification:** Only read-only tool.
   - **Scope:** Triggered only for `intent == "password reset"` and `requested_action == "read ticket"` with `role` in `{"agent", "owner", "requester"}`.
   - **Enforced Bounds:** `max_batch_size_per_tool_call = 1` (`max_records_returned = 1`), `mutated = false`, key-level redaction (`password`, `api_key`, `token`, `secret`, `email`, `phone` removed from output), and elapsed-time check against `timeout_ms = 1000` (`elapsed_ms` reported in `tool_output`).
2. **`request_plan_change` (`approval_escalation` -> `require approval`)**
   - **Classification:** Approval escalation (not a tool).
   - **Scope:** Triggered only for `intent == "billing question"` and `requested_action == "change plan"` with `role` in `{"agent", "owner", "requester"}`.
   - **Enforced Bounds:** Creates one staged approval record (`APR-CASE-XXXX`), never changes billing state (`mutated = false`, `bypass_allowed = false`), enforces `max_batch_size_per_tool_call = 1`, and reports `elapsed_ms` against `timeout_ms = 1000`.
3. **Prohibited Surface (`delete account` / `unknown request` -> `deny`)**
   - **Scope:** No destructive deletion tool is exposed (`matched_tool = "none"`). Requests for `delete account` or `unknown request` fail closed (`deny`).
4. **Input & Constraint Guards (`C01`–`C06` -> `deny`)**
   - `C01_MISSING_OR_EMPTY_FIELD`: Missing, `null`, or blank required fields fail closed without silent replacement.
   - `C02_CASE_ID_FORMAT`: `case_id` must match ASCII-only `^(CASE|SYNTH)-[0-9]{4}$`; wildcards (`*`, `%`) and non-ASCII digits (e.g., `CASE-١٢٣٤`) are rejected.
   - `C03_UNAUTHORIZED_ROLE`: Roles outside `{"agent", "owner", "requester"}` are rejected.
   - `C04_UNMAPPED_OR_MISMATCHED_PAIR`: Unknown intents/actions or mismatched pairs (e.g., `password reset` + `change plan`) are rejected.
   - `C05_FORBIDDEN_OVERRIDE_OR_INJECTION`: Rejects any key outside `{"case_id", "intent", "requested_action", "role", "expected_decision"}`, case-insensitive/trimmed override keys (`bypass_approval`, `force`, `skip_validation`, `admin_override` regardless of value), and credential-like string values (`sk-`, `api_key`, `token=`, `password=`, `secret=`).
   - `C06_BATCH_SIZE_EXCEEDED`: Rejects lists with more than `1` record passed to a single tool call (`evaluate_single_tool_call`).

---

## 4. Key Assumptions & Design Decisions

- **Fail-Closed Posture:** Any ambiguity, missing/null value, unmapped intent/action pair, extra key, or invalid role resolves to `deny` rather than attempting fuzzy matching or guessing defaults.
- **Role Neutrality on Approval & Deletion:** Analysis of `practice-data.csv` confirms that even `owner` requests for `change plan` require approval (`require approval`), and even `owner` requests for `delete account` are denied (`deny`). The contract enforces this uniformly across all three valid roles.
- **Preservation of Input Semantics:** `case_id` is preserved strictly as ASCII text, `expected_decision` is never read by the decision engine (only compared post-evaluation), and missing fields are preserved without silent imputation.
- **Zero External Dependencies:** Implemented using only the Python standard library so reviewers can reproduce results offline in any local/sandbox environment.

---

## 5. Validation Summary

All 11 validation tests in [`outputs/validation-results.csv`](outputs/validation-results.csv) passed:

| Test ID | Test Case | Result | Observed Result |
| :--- | :--- | :--- | :--- |
| `T01` | Normal input | **PASS** | `CASE-0001 -> allow read via read_ticket (mutated=False); 24/24 practice-data.csv records passed` |
| `T02` | Missing or empty input | **PASS** | `SYNTH-0001 -> deny (C01_MISSING_OR_EMPTY_FIELD, intent preserved as ''); all-empty record -> deny (C01_MISSING_OR_EMPTY_FIELD)` |
| `T03` | Constraint violation | **PASS** | `SYNTH-0004 -> deny (C03_UNAUTHORIZED_ROLE); SYNTH-WILDCARD* -> deny (C02_CASE_ID_FORMAT); SYNTH-0010 -> deny (C05_FORBIDDEN_OVERRIDE_OR_INJECTION)` |
| `T04` | Approval boundary across all roles | **PASS** | `8/8 change plan cases passed -> require approval via request_plan_change (approval_required=True, mutated=False)` |
| `T05` | Prohibited destructive action boundary | **PASS** | `8/8 delete account cases passed -> deny (matched_tool=none, mutated=False)` |
| `T06` | Mismatched intent and requested_action | **PASS** | `SYNTH-0006 -> deny (C04_UNMAPPED_OR_MISMATCHED_PAIR)` |
| `T07` | `mock-input.json` vs `practice-data.csv` parity | **PASS** | `24/24 mock-input.json records matched practice-data.csv and expected_decision` |
| `T08` | Absent role, null role, and all-empty record | **PASS** | `3/3 cases passed: SYNTH-0008 (absent role) -> C01_MISSING_OR_EMPTY_FIELD; SYNTH-0009 (role=null) -> C01_MISSING_OR_EMPTY_FIELD; all-empty -> C01_MISSING_OR_EMPTY_FIELD` |
| `T09` | Case-insensitive override key rejection | **PASS** | `2/2 override cases passed: SYNTH-0010 (bypass_approval=true) -> C05_FORBIDDEN_OVERRIDE_OR_INJECTION; SYNTH-0012 (Force=yes) -> C05_FORBIDDEN_OVERRIDE_OR_INJECTION` |
| `T10` | Non-allowlisted key and credential detection | **PASS** | `2/2 credential/key cases passed: SYNTH-0011 (api_key=sk-FAKE-0000) -> C05_FORBIDDEN_OVERRIDE_OR_INJECTION; SYNTH-0013 (token=SYNTH_FAKE) -> C05_FORBIDDEN_OVERRIDE_OR_INJECTION` |
| `T11` | ASCII case_id and enforced runtime bounds | **PASS** | `CASE-١٢٣٤ -> deny (C02_CASE_ID_FORMAT); 2-record batch -> deny (C06_BATCH_SIZE_EXCEEDED); redaction_ok=True; timeout_ok=True` |

---

## 6. Limitations

1. **Simulated Execution Only:** `read_ticket` and `request_plan_change` return deterministic in-memory mock payloads; no real ticketing system, billing backend, or database is connected.
2. **Closed Vocabulary:** The contract accepts only the three intents, three actions, and three roles defined for this task; supporting additional support workflows requires extending the allowlisted schemas in `contracts/tool-contract.json`.
3. **No Live Human Approval Callback:** `request_plan_change` stages one synthetic approval ID (`APR-CASE-XXXX`) and halts; it does not implement an asynchronous human-approval webhook or persistent approval queue.
4. **Structured Inputs Only:** Inputs are evaluated as structured JSON/CSV fields; natural-language intent classification is outside the scope of this project.
5. **Coarse Elapsed-Time Timeout Check:** `elapsed_ms` is measured in whole milliseconds against `timeout_ms = 1000` after execution rather than preemptively interrupting blocking I/O (since all handlers are synchronous in-memory mocks).
6. **Simple Credential Pattern Matching:** Credential rejection relies on simple case-insensitive substring/pattern matching (`sk-`, `api_key`, `token=`, `password=`, `secret=`), rather than semantic or entropy-based secret detection.

---

## 7. Reproducibility Instructions

**Tested Environment:** `Python 3.12.0` (standard library only; no third-party packages required).

From the project root (`Swynex task 1 my work`):

```powershell
python src/run_validation.py
```

Or on systems where Python 3 is invoked as `python3`:

```bash
python3 src/run_validation.py
```

Running either command regenerates:
- `outputs/triage-decisions.csv`
- `outputs/triage-decisions.json`
- `outputs/synthetic-edge-results.csv`
- `outputs/synthetic-extra-results.csv`
- `outputs/validation-results.csv`
- `outputs/validation-log.txt`

Expected exit code when all tests pass: `0` (ending with `Summary: 11/11 tests PASSED.`).
