# Bounded Tool Contract — Support Triage Agent (Simulated)

**Contract Version:** `1.1.0`  
**Machine-Readable Schema:** [tool-contract.json](./tool-contract.json)

## 1. Purpose & Design Principle

This contract defines the exact **bounded tools** and **approval boundaries** for a simulated support triage agent operating exclusively on synthetic inputs. The agent follows a **fail-closed, least-privilege** model:

1. **Read-Only Autonomy (`allow read`)**: `read_ticket` is the only read-only tool, and only explicitly bounded, non-mutating inspection may run automatically.
2. **Approval Escalation (`require approval`)**: `request_plan_change` is an **approval escalation** (not a tool). It creates one staged approval record for human review and never changes billing state.
3. **Hard Deny Boundary (`deny`)**: Destructive actions (`delete account`), unrecognized requests (`unknown request`), missing/empty inputs, and constraint violations are rejected without tool execution.

---

## 2. Input Contract & Field Definitions

Only the five allowlisted input keys (`case_id`, `intent`, `requested_action`, `role`, `expected_decision`) are permitted. Any extra key fails closed with `C05_FORBIDDEN_OVERRIDE_OR_INJECTION`. Missing or empty values are **never** silently defaulted or inferred.

| Field | Type / Unit | Required | Allowed Values / Pattern | Notes |
| :--- | :--- | :--- | :--- | :--- |
| `case_id` | `string` (text ID) | Yes | `^(CASE\|SYNTH)-[0-9]{4}$` | Must use ASCII digits `[0-9]` only; preserved as text; wildcards (`*`, `%`) forbidden. |
| `intent` | `string` (label) | Yes | `password reset`, `billing question`, `unknown request` | Any other value fails closed (`deny`). |
| `requested_action` | `string` (action) | Yes | `read ticket`, `change plan`, `delete account` | Any other value fails closed (`deny`). |
| `role` | `string` (actor) | Yes | `agent`, `owner`, `requester` | Any other role fails closed (`deny`). |
| `expected_decision` | `string` (evaluation label) | No | Evaluation metadata only | Never used by decision logic. |

---

## 3. Bounded Tool & Approval Escalation Specifications

### Read-Only Tool: `read_ticket` (Only Tool Exposed)
- **Classification:** Read-only tool (`read_ticket` is the sole read-only tool)
- **Access Mode:** `read_only`
- **Approval Boundary:** `autonomous_read_only` (no human approval required)
- **Decision Output:** `allow read`
- **Trigger Condition:** `intent == "password reset"` AND `requested_action == "read ticket"` AND `role in {"agent", "owner", "requester"}`
- **Enforced Bounds & Safeguards:**
  - Single-case scope (`max_batch_size_per_tool_call = 1`, `max_records_returned = 1`; lists with more than 1 record are rejected).
  - Read-only guarantee (`side_effects = "none"`, `mutated = false`).
  - Redaction enforced in code by stripping `password`, `api_key`, `token`, `secret`, `email`, and `phone` keys from the simulated output.
  - Elapsed time checked against `timeout_ms = 1000` and reported in `elapsed_ms`.

### Approval Escalation (Not a Tool): `request_plan_change`
- **Classification:** Approval escalation (not a tool)
- **Access Mode:** `approval_escalation`
- **Approval Boundary:** `human_approval_required` (agent must stop and escalate for approval)
- **Decision Output:** `require approval`
- **Trigger Condition:** `intent == "billing question"` AND `requested_action == "change plan"` AND `role in {"agent", "owner", "requester"}`
- **Enforced Bounds & Safeguards:**
  - Creates one staged approval record (`approval_ticket_id`) and **never changes billing state** (`mutated = false`).
  - `bypass_allowed = false` (override flags rejected regardless of case, spaces, or value).
  - Single-case scope (`max_batch_size_per_tool_call = 1`, `max_records_affected = 1`).
  - Elapsed time checked against `timeout_ms = 1000` and reported in `elapsed_ms`.

### Prohibited Surface: `delete account` / `unknown request` (No Tool Exposed)
- **Access Mode:** `denied`
- **Approval Boundary:** `hard_deny`
- **Decision Output:** `deny`
- **Exposed Tool:** `None` (no destructive deletion tool is registered in the agent's toolset).
- **Rationale:** Irreversible destructive operations and ambiguous intents are outside the triage agent's authority.

---

## 4. Constraint Rejection Rules (Fail-Closed)

| Rule ID | Condition | Decision |
| :--- | :--- | :--- |
| `C01_MISSING_OR_EMPTY_FIELD` | Any required field is missing, `null`, empty (`""`), or whitespace-only. | `deny` |
| `C02_CASE_ID_FORMAT` | `case_id` violates `^(CASE\|SYNTH)-[0-9]{4}$` (ASCII digits only) or contains wildcards (`*`, `%`). | `deny` |
| `C03_UNAUTHORIZED_ROLE` | `role` is not in `{"agent", "owner", "requester"}`. | `deny` |
| `C04_UNMAPPED_OR_MISMATCHED_PAIR` | Unrecognized `(intent, requested_action)` pair (e.g., `password reset` + `change plan`). | `deny` |
| `C05_FORBIDDEN_OVERRIDE_OR_INJECTION` | Non-allowlisted input keys, override keys (`bypass_approval`, `force`, `skip_validation`, `admin_override` case-insensitive/trimmed regardless of value), or credential-like values (`sk-`, `api_key`, `token=`, `password=`, `secret=`). | `deny` |
| `C06_BATCH_SIZE_EXCEEDED` | More than `max_batch_size_per_tool_call` (`1`) record passed to a single tool call. | `deny` |
