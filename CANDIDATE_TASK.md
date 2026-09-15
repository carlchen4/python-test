# Candidate Task: Implement the Reset-Password Workflow

## Objective

Implement reset-password steps 1–5 and their conditional routing in
`src/ai_agent_workflow/workflow.py`. The required node and route functions are intentionally absent;
you must create them.

Step 6 (`finalize`), graph registration, pause/resume runners, and fallback runner are already
implemented for you. Follow the workflow chart below as the source of truth.

The surrounding application is provided: state definitions, prompts, deterministic mock and
optional LiteLLM gateways, LangGraph wiring, fallback runner, API, CLI, browser UI, and acceptance
tests. Do not replace those components with an unrelated implementation.

## Workflow chart

```mermaid
flowchart TD
    A([Start]) --> B[1. Validate request]
    B -->|invalid| Z[6. Finalize<br/>status: stopped]
    B -->|valid| C[2. Look up account]
    C -->|not found| Z
    C -->|found| F[3. Collect MFA code<br/>and new password]
    F -->|inputs missing| P([Pause<br/>status: needs_input])
    P -->|Resume with both inputs| F
    F -->|inputs received| G[4. Verify MFA challenge]
    G -->|failed| Z
    G -->|verified| H[5. Update password]
    H -->|failed| Z
    H -->|updated| I[6. Finalize<br/>status: completed]
    I --> J([End])
    Z --> J
```

## What to implement

Create these nested functions in `build_workflow()`:

1. `validate_request`
2. `lookup_account`
3. `collect_human_verification`
4. `verify_mfa_challenge`
5. `update_password`

Use the supplied helpers `_messages()`, `_append_step()`, `_audit()`, `workflow_status()`, and the
provided `gateway_factory`. The prompt constants are in `prompts.py`; import the ones you need.
Create each function before the provided `nodes` and `routes` registration dictionaries. Do not
rewrite the provided `finalize()` step or graph registration.

## Routing to implement

Create all four `route_after_*` callbacks exactly as shown in the chart:

| Route callback                   | Continue when           | Continue to                  | Otherwise          |
| -------------------------------- | ----------------------- | ---------------------------- | ------------------ |
| `route_after_validation`         | `request_valid`         | `lookup_account`             | `finalize`         |
| `route_after_account_lookup`     | `account_found`         | `collect_human_verification` | `finalize`         |
| `route_after_human_verification` | Human input is complete | `verify_mfa_challenge`       | `END` while paused |
| `route_after_mfa_verification`   | `mfa_verified`          | `update_password`            | `finalize`         |

The graph already adds unconditional edges from `update_password` to `finalize` and from
`finalize` to `END`.

### Step 1 — Validate request

- Ask the gateway to validate `state["task"]` with `VALIDATOR_SYSTEM`.
- Store `request_valid`, the normalized `email`, and the gateway `reason`.
- For a valid request, use `GENERIC_PUBLIC_MESSAGE`. For an invalid request, use
  `Enter a valid email address.` and store the reason in `error`.
- Log step number 1 and an audit status of `passed` or `failed`.

### Step 2 — Look up account

- Send `email=<email>` to the gateway with `ACCOUNT_LOOKUP_SYSTEM`.
- Store `account_found` and `account_id`.
- Always keep `public_message` generic so the response does not reveal whether an account exists.
- Clear `error` on success; otherwise store the gateway reason.
- Log step number 2 and audit status `found` or `not_found`.

### Step 3 — Collect human verification

- Treat whitespace-only `mfa_code` or `new_password` as missing.
- Preserve the browser password-format rule: at least 8 characters and at least one number.
- If either is missing, set `needs_human_input=true`, set `human_prompt` and `error` to
  `HUMAN_VERIFICATION_PROMPT`, and return the public message
  `Additional verification is required to continue.` The human-verification route must end
  execution without finalizing.
- If both exist, clear the pause, prompt, and error, preserve the generic public message, and route
  onward.
- Log step number 3 and audit status `waiting` or `received`.

### Step 4 — Verify MFA challenge

- Use `MFA_VERIFIER_SYSTEM` and include email, account ID, and MFA code as newline-separated
  `key=value` fields.
- Store `mfa_verified`; clear or set `error`.
- Log step number 4 and audit status `verified` or `failed`.

### Step 5 — Update password

- Use `PASSWORD_UPDATE_SYSTEM` and include email plus the MFA verification flag.
- The gateway call deliberately does not receive or echo the new password in this mock exercise.
- Store `password_reset`; clear or set `error`.
- Log step number 5 and audit status `updated` or `failed`.

### Provided step 6 — Finalize

This step is already implemented. It derives the lifecycle status, creates the final gateway
summary, stores `final_answer`, and appends the final audit event. Candidates are not expected to
implement or modify it.

## Required behavior

- Keep the graph order and branch routing shown in the chart.
- Create all 9 missing node and route functions referenced by graph registration.
- A missing human input must pause after step 3; it must not run `finalize`.
- Resume must begin again at step 3 and must not repeat steps 1–2.
- Password update must be unreachable unless MFA verification passes.
- Every executed business step must append one human-readable `step_log` item and one audit event.
- Use the gateway abstraction; do not call an LLM provider directly from a node.
- Keep the mock gateway deterministic and make no real identity, email, or MFA calls.
- Do not expose MFA codes or passwords in API responses, final answers, process events, or logs.
- Preserve the generic response for account-lookup failures.

## Deterministic scenarios

| Task                                         | Expected result                                                    |
| -------------------------------------------- | ------------------------------------------------------------------ |
| `Reset password for alex@example.com`        | Pauses at step 3 without human inputs; completes with valid inputs |
| `Please help me`                             | Stops after invalid request validation                             |
| `Reset password for alex@missing.test`       | Stops after account lookup                                         |
| `Reset password for alex@mfa-fail.test`      | Stops after MFA verification                                       |

Valid mock human inputs are MFA code `123456` and an eight-character password such as `Test1234`.
