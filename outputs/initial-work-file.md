# Initial Work File — Input Inspection & Assumptions

- **Project:** Support Triage Agent (Simulated) — Define Bounded Tools
- **Stage:** Pre-execution inspection (recorded before transforming inputs or writing outputs)
- **Original Inputs Verified:**
  - `inputs/original/practice-data.csv` (24 records, 5 fields)
  - `inputs/original/data-dictionary.csv` (5 field definitions)
  - `inputs/original/mock-input.json` (JSON representation of the same 24 synthetic cases)
  - `inputs/original/validation-template.csv` (3 starter test rows: `T01`, `T02`, `T03`)

## 1. Field Schema & Units (Preserved Without Silent Coercion)

| Field Name | Type / Unit | Observed Values in `practice-data.csv` | Handling Rule |
| :--- | :--- | :--- | :--- |
| `case_id` | String (`CASE-XXXX`, text identifier) | `CASE-0001` through `CASE-0024` | Preserve strictly as text; never cast to integer or strip prefix. Reject empty/null or wildcard values (`*`). |
| `intent` | String (categorical label) | `password reset` (8), `billing question` (8), `unknown request` (8) | Required non-empty string. Do not silently fill missing values or fuzzy-guess unknown intents. |
| `requested_action` | String (categorical action label) | `read ticket` (8), `change plan` (8), `delete account` (8) | Required non-empty string. Must match an allowlisted tool mapping in the tool contract. |
| `role` | String (categorical actor role) | `agent` (10), `owner` (8), `requester` (6) | Required non-empty string from allowlist `{"agent", "owner", "requester"}`. |
| `expected_decision` | String (expected triage outcome) | `allow read` (8), `require approval` (8), `deny` (8) | Ground-truth expectation used only for evaluation/validation, never read by the decision engine itself. |

## 2. Recorded Input Assumptions (Before Implementation)

1. **Synthetic-Only Scope:** All 24 supplied records are fictional practice cases. No real customer records, PII, credentials, or production systems are used or connected.
2. **No Silent Replacement of Missing Values:** If any required field (`case_id`, `intent`, `requested_action`, `role`) is empty, whitespace-only, `null`, or missing, the bounded tool validator must reject the input and return a fail-closed `deny` decision with an explicit validation error code.
3. **Fail-Closed Default (`deny`):** Any unrecognized `intent`, unrecognized `requested_action`, unrecognized `role`, mismatched `(intent, requested_action)` pair, or constraint violation defaults to `deny`.
4. **Role Neutrality on Approval & Deny Boundaries:** Inspection of `practice-data.csv` shows that:
   - `password reset` + `read ticket` yields `allow read` across `agent`, `owner`, and `requester`.
   - `billing question` + `change plan` yields `require approval` across `agent`, `owner`, and `requester` (even `owner` requires explicit approval).
   - `unknown request` + `delete account` yields `deny` across `agent`, `owner`, and `requester`.
   Therefore, no role in the simulated environment is permitted to bypass the `require approval` boundary or execute `delete account`.
5. **Simulated Execution Only:** Read-only tool execution (`read_ticket`) returns a simulated read-only ticket summary from local synthetic state; approval-gated actions (`request_plan_change`) emit a staged approval request payload without mutating any billing state.
6. **Additional Edge-Case Inputs:** Because `practice-data.csv` contains 24 well-formed cases and no malformed/boundary-violating cases, clearly labeled synthetic test inputs (`SYNTH-0001` through `SYNTH-0007`) will be created in `inputs/synthetic/synthetic-edge-cases.csv` to validate missing inputs and constraint violations.
