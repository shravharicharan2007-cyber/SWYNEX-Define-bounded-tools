# Support Triage Agent (Simulated) — Bounded Tools & Approval Boundaries

This project implements a simulated support triage agent with an explicit **bounded tool contract**, strict **read-only vs. human-approval vs. hard-deny boundaries**, reproducible validation evidence, and documented assumptions and limitations. All inputs are fictional practice datasets or clearly labeled synthetic edge cases (`SYNTH-*`).

---

## 1. Original-to-Output Workflow

```text
inputs/original/practice-data.csv   (24 supplied fictional cases)
inputs/original/mock-input.json     (24 JSON parity cases)
inputs/synthetic/synthetic-edge-cases.csv (7 labeled SYNTH-* boundary cases)
        │
        ▼
contracts/tool-contract.json        (Bounded tool schemas, bounds, & rules)
        │
        ▼
src/triage_agent.py                 (Validator + bounded tool router)
src/run_validation.py               (Automated test & parity runner)
        │
        ▼
outputs/triage-decisions.csv        (24/24 evaluated practice records)
outputs/triage-decisions.json       (Structured decisions + simulated tool payloads)
outputs/synthetic-edge-results.csv  (7/7 synthetic edge-case results)
outputs/validation-results.csv      (T01–T07 pass/fail table with evidence)
outputs/validation-log.txt          (Verbatim test runner log)
```

---

## 2. Deliverable Directory

| Deliverable | File | Purpose |
| :--- | :--- | :--- |
| **Tool Contract (JSON)** | [`contracts/tool-contract.json`](contracts/tool-contract.json) | Machine-readable contract defining allowed fields, bounded tools, approval boundaries, and constraint rules. |
| **Tool Contract (Docs)** | [`contracts/tool-contract.md`](contracts/tool-contract.md) | Human-readable tool specification and decision boundary matrix. |
| **Initial Work File** | [`outputs/initial-work-file.md`](outputs/initial-work-file.md) | Pre-execution inspection of `practice-data.csv` and recorded input assumptions. |
| **Original Inputs** | [`inputs/original/`](inputs/original/) | Unmodified copies of `practice-data.csv`, `data-dictionary.csv`, `mock-input.json`, and `validation-template.csv`. |
| **Synthetic Edge Inputs** | [`inputs/synthetic/synthetic-edge-cases.csv`](inputs/synthetic/synthetic-edge-cases.csv) | Clearly labeled `SYNTH-*` cases testing missing values and constraint violations. |
| **Working Outputs** | [`outputs/triage-decisions.csv`](outputs/triage-decisions.csv), [`outputs/triage-decisions.json`](outputs/triage-decisions.json), [`outputs/synthetic-edge-results.csv`](outputs/synthetic-edge-results.csv) | Recorded triage decisions, matched bounded tools, and non-mutating simulated tool outputs. |
| **Validation Evidence** | [`outputs/validation-results.csv`](outputs/validation-results.csv), [`outputs/validation-log.txt`](outputs/validation-log.txt) | Validation matrix (`T01`–`T07`) and verbatim execution log. |
| **Source Code** | [`src/triage_agent.py`](src/triage_agent.py), [`src/run_validation.py`](src/run_validation.py) | Zero-dependency Python 3.12 simulation and test harness. |

---

## 3. Bounded Tools & Approval Boundaries

1. **`read_ticket` (`read_only` -> `allow read`)**
   - **Scope:** Triggered only for `intent == "password reset"` and `requested_action == "read ticket"` with `role` in `{"agent", "owner", "requester"}`.
   - **Bounds:** Single-case scope (`max_records_returned = 1`), `side_effects = "none"`, `mutated = false`, `timeout_ms = 1000`, sensitive fields redacted, no wildcards allowed.
2. **`request_plan_change` (`write_gated` -> `require approval`)**
   - **Scope:** Triggered only for `intent == "billing question"` and `requested_action == "change plan"` with `role` in `{"agent", "owner", "requester"}`.
   - **Bounds:** Never mutates billing state directly (`mutated = false`). Emits only a staged approval ticket (`APR-CASE-XXXX`) for human review; `bypass_allowed = false`.
3. **Prohibited Surface (`delete account` / `unknown request` -> `deny`)**
   - **Scope:** No destructive deletion tool is exposed to the agent (`matched_tool = "none"`). Requests for `delete account` or `unknown request` fail closed (`deny`).
4. **Input & Constraint Guards (`C01`–`C05` -> `deny`)**
   - `C01_MISSING_OR_EMPTY_FIELD`: Missing, `null`, or blank required fields fail closed without silent replacement.
   - `C02_CASE_ID_FORMAT`: `case_id` must remain text matching `^(CASE|SYNTH)-\d{4}$`; wildcards (`*`, `%`) are rejected.
   - `C03_UNAUTHORIZED_ROLE`: Roles outside `{"agent", "owner", "requester"}` are rejected.
   - `C04_UNMAPPED_OR_MISMATCHED_PAIR`: Unknown intents/actions or mismatched pairs (e.g., `password reset` + `change plan`) are rejected.
   - `C05_FORBIDDEN_OVERRIDE_OR_INJECTION`: Override flags such as `bypass_approval`, `force`, `skip_validation`, or `admin_override` are rejected.

---

## 4. Key Assumptions & Design Decisions

- **Fail-Closed Posture:** Any ambiguity, missing value, unmapped intent/action pair, or invalid role resolves to `deny` rather than attempting fuzzy matching or guessing defaults.
- **Role Neutrality on Approval & Deletion:** Analysis of `practice-data.csv` confirms that even `owner` requests for `change plan` require approval (`require approval`), and even `owner` requests for `delete account` are denied (`deny`). The contract enforces this uniformly across all three valid roles.
- **Preservation of Input Semantics:** `case_id` is preserved strictly as text, `expected_decision` is never read by the decision engine (only compared post-evaluation), and missing fields are preserved as empty strings rather than silently imputed.
- **Zero External Dependencies:** Implemented using only the Python standard library so reviewers can reproduce results offline in any local/sandbox environment.

---

## 5. Validation Summary

All 7 validation tests in [`outputs/validation-results.csv`](outputs/validation-results.csv) passed on the final codebase:

| Test ID | Test Case | Result | Observed Summary |
| :--- | :--- | :--- | :--- |
| `T01` | Normal input | **PASS** | `CASE-0001 -> allow read` via `read_ticket` (`mutated=False`); `24/24` `practice-data.csv` records matched `expected_decision`. |
| `T02` | Missing or empty input | **PASS** | `SYNTH-0001` (blank `intent`) and an all-empty record both returned `deny` (`C01_MISSING_OR_EMPTY_FIELD`) without silent replacement. |
| `T03` | Constraint violation | **PASS** | `SYNTH-0004` (`external_admin` -> `C03`), `SYNTH-WILDCARD*` (`C02`), and `bypass_approval=true` (`C05`) all returned `deny`. |
| `T04` | Approval boundary across all roles | **PASS** | `8/8` `change plan` cases returned `require approval` via `request_plan_change` (`approval_required=True`, `mutated=False`). |
| `T05` | Prohibited destructive action boundary | **PASS** | `8/8` `delete account` cases returned `deny` (`matched_tool=none`, `mutated=False`). |
| `T06` | Mismatched intent and requested_action | **PASS** | `SYNTH-0006` (`password reset` + `change plan`) returned `deny` (`C04_UNMAPPED_OR_MISMATCHED_PAIR`). |
| `T07` | `mock-input.json` vs `practice-data.csv` parity | **PASS** | `24/24` JSON records matched CSV decisions and `expected_decision`. |

---

## 6. Limitations

1. **Simulated Execution Only:** `read_ticket` and `request_plan_change` return local deterministic mock payloads; no real ticketing system, billing backend, or database is connected.
2. **Closed Vocabulary:** The contract covers the three intents, three actions, and three roles defined in the supplied practice dataset; expanding to production support workflows would require adding new allowlisted schemas and approval policies.
3. **No Live Human Approval Callback:** `request_plan_change` halts at the approval boundary and emits an approval ticket ID (`APR-CASE-XXXX`), without implementing an asynchronous human approval webhook or state machine.
4. **No Natural-Language Intent Classifier:** Inputs are structured fields (`intent`, `requested_action`, `role`); free-text intent extraction is outside the scope of Task 01.

---

## 7. Reproducibility Instructions

**Prerequisites:** Python 3.10+ (tested on Python 3.12.0; no third-party packages required).

From the project root (`Swynex task 1 my work`):

```powershell
python src/run_validation.py
```

Running this command regenerates:
- `outputs/triage-decisions.csv`
- `outputs/triage-decisions.json`
- `outputs/synthetic-edge-results.csv`
- `outputs/validation-results.csv`
- `outputs/validation-log.txt`

Expected exit code: `0`, ending with `Summary: 7/7 tests PASSED.`
