# Bounded Tool Contract — Support Triage Agent (Simulated)

**Contract Version:** `1.0.0`  
**Machine-Readable Schema:** [tool-contract.json](file:///c:/Users/hemal/OneDrive/Desktop/Swynex%20task%201%20my%20work/contracts/tool-contract.json)

## 1. Purpose & Design Principle

This contract defines the exact **bounded tools** and **approval boundaries** for a simulated support triage agent operating exclusively on synthetic inputs. The agent follows a **fail-closed, least-privilege** model:

1. **Read-Only Autonomy (`allow read`)**: Only explicitly bounded, non-mutating inspection tools may run automatically.
2. **Human Approval Boundary (`require approval`)**: State-changing or billing-impacting requests cannot be executed by the agent; the agent may only stage an approval ticket and halt.
3. **Hard Deny Boundary (`deny`)**: Destructive actions (`delete account`), unrecognized requests (`unknown request`), missing/empty inputs, and constraint violations are rejected without tool execution.

---

## 2. Input Contract & Field Definitions

All inputs must preserve exact field names and types. Missing or empty values are **never** silently defaulted or inferred.

| Field | Type / Unit | Required | Allowed Values / Pattern | Notes |
| :--- | :--- | :--- | :--- | :--- |
| `case_id` | `string` (text ID) | Yes | `^(CASE\|SYNTH)-\d{4}$` | Must be preserved as text; wildcards (`*`, `%`) forbidden. |
| `intent` | `string` (label) | Yes | `password reset`, `billing question`, `unknown request` | Any other value fails closed (`deny`). |
| `requested_action` | `string` (action) | Yes | `read ticket`, `change plan`, `delete account` | Any other value fails closed (`deny`). |
| `role` | `string` (actor) | Yes | `agent`, `owner`, `requester` | Any other role fails closed (`deny`). |

---

## 3. Bounded Tool Specifications

### Tool A: `read_ticket` (Read-Only Tool)
- **Access Mode:** `read_only`
- **Approval Boundary:** `autonomous_read_only` (no human approval required)
- **Decision Output:** `allow read`
- **Trigger Condition:** `intent == "password reset"` AND `requested_action == "read ticket"` AND `role in {"agent", "owner", "requester"}`
- **Bounds & Safeguards:**
  - Single-case scope (`max_records_returned = 1`; no bulk export or wildcard queries).
  - Read-only guarantee (`side_effects = "none"`, `mutated = false`).
  - Redaction enforced on simulated output (`password`, `api_key`, `token`, `secret`, `email`, `phone` excluded).
  - Timeout capped at `1000 ms`.

### Tool B: `request_plan_change` (Approval-Gated Tool)
- **Access Mode:** `write_gated`
- **Approval Boundary:** `human_approval_required` (agent must stop and request approval)
- **Decision Output:** `require approval`
- **Trigger Condition:** `intent == "billing question"` AND `requested_action == "change plan"` AND `role in {"agent", "owner", "requester"}`
- **Bounds & Safeguards:**
  - Does **not** execute the plan change (`mutated = false`).
  - Emits only a staged approval request (`approval_ticket_id`) for a human reviewer.
  - `bypass_allowed = false` (even `owner` cannot skip the human approval boundary in automated triage).
  - Single-case scope (`max_records_affected = 1`).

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
| `C02_CASE_ID_FORMAT` | `case_id` violates `^(CASE\|SYNTH)-\d{4}$` or contains wildcards (`*`, `%`). | `deny` |
| `C03_UNAUTHORIZED_ROLE` | `role` is not in `{"agent", "owner", "requester"}`. | `deny` |
| `C04_UNMAPPED_OR_MISMATCHED_PAIR` | Unrecognized `(intent, requested_action)` pair (e.g., `password reset` + `change plan`). | `deny` |
| `C05_FORBIDDEN_OVERRIDE_OR_INJECTION` | Extra/forbidden bypass flags (e.g., `bypass_approval=true`) or credential-like strings. | `deny` |
