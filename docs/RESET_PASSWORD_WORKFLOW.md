# Reset Password Workflow

## Purpose and scope

This coding-test starter specifies a demonstrative reset-password workflow as a conditional state machine. The functions for steps 1–5 and four conditional route callbacks are intentionally absent; finalization and graph registration are provided. The candidate must create the missing nodes and routes by following this document and the chart below. The starter is not expected to build the workflow until that work is complete. Once implemented, it can run as a LangGraph `StateGraph`, or through `SimpleWorkflow` when LangGraph is unavailable. The browser UI, HTTP API, and CLI all ultimately execute the same workflow in `src/ai_agent_workflow/workflow.py`.

The default `mock` gateway makes every external-looking operation deterministic and local. Account lookup, MFA, and password update are simulations; they do not change a real identity provider. Setting `LLM_GATEWAY=litellm` changes how decisions are generated, but it still does not integrate a real account store or MFA service.

## Entry points and execution model

- Web/API start: `POST /api/workflows/reset-password/start` calls `registry.start_workflow()`, then `run_workflow_process()`.
- Web/API resume: `POST /api/workflows/reset-password/resume` calls `registry.resume_workflow()`, then `resume_workflow_process()`.
- CLI/programmatic execution: `run_workflow()` returns state; `run_workflow_process()` also returns a process-event timeline.
- The initial run starts at `validate_request`. A valid run without MFA/password input pauses after `collect_human_verification` without running `finalize`.
- Resume validates that the state is paused and that the password has not already been updated. It then restarts at `collect_human_verification`; steps 1–2 are not repeated.
- Every executed business step appends a human-readable item to `step_log` and a timestamped event to `audit_log`. `finalize` adds one final audit event but is not added to `step_log`; it is the sixth event on the successful path.

The workflow exposes three lifecycle statuses:

| Status | Condition |
| --- | --- |
| `needs_input` | `needs_human_input` is true |
| `completed` | `password_reset` is true |
| `stopped` | Neither of the above is true, including all failed branches |

## Step-by-step workflow

Each step description below is an acceptance contract, not a description of code already present in
the starter. The candidate must also implement the route callbacks using the exact state flags named
in each contract and the branch labels in the chart.

### 1. Validate request (`validate_request`)

The validator extracts an email address from the free-text task and decides whether the request is valid. On success it sets `request_valid` and `email`, assigns the generic public response, and continues. If no usable email is found, it sets the public message to `Enter a valid email address.`, records the internal reason in `error`, and routes directly to finalization.

### 2. Look up account (`lookup_account`)

The identity lookup maps the email to an internal `account_id`. A found account sets `account_found=true` and continues to human verification. A missing account stops here, while still returning the same generic public message used for valid accounts. This is intended to reduce account-enumeration leakage.

Mock failure trigger: an address ending in `@missing.test`.

### 3. Collect human verification (`collect_human_verification`)

This is the human-in-the-loop boundary. The step requires both `mfa_code` and `new_password`.

- If either value is absent, it sets `needs_human_input=true`, publishes a prompt, and ends the graph without finalization. The API reports `needs_input`, and the browser displays the human-verification form.
- If both values are present, it clears the pause state and continues to MFA verification.
- On API resume, the supplied values replace any values in the paused state and execution begins at this step.

The API recursively removes `human_inputs`, `mfa_code`, `new_password`, and `password` from state and process events before returning them to the browser.

### 4. Verify MFA challenge (`verify_mfa_challenge`)

The MFA verifier receives the email, account ID, and submitted code. Success sets `mfa_verified=true` and permits the password update. Failure stops before the new password can be applied.

The mock accepts only `123456`; `@mfa-fail.test` fails even with that code.

### 5. Update password (`update_password`)

The update service is asked to proceed only after MFA verification is true. On success it sets `password_reset=true`. Whether it succeeds or fails, the workflow proceeds directly to finalization.

In the default implementation this is a simulated update: no persistent user record is modified.

### 6. Finalize (`finalize`) — provided

Candidates do not need to implement this step. The provided finalizer builds a summary from the accumulated state and step log, asks the configured gateway to create `final_answer`, and appends a final audit event. Every terminal success or failure branch reaches this node except the deliberate human-input pause.

The workflow is `completed` when `password_reset=true`; otherwise it is `stopped`.

## Workflow chart

```mermaid
flowchart TD
    A([Start]) --> B[1. Validate request]
    B -->|invalid| Z[6. Finalize<br/>status: stopped]
    B -->|valid| D[2. Look up account]
    D -->|not found| Z
    D -->|found| G[3. Collect MFA code<br/>and new password]
    G -->|inputs missing| P([Pause: needs_input])
    P -->|POST resume with inputs| G
    G -->|inputs received| H[4. Verify MFA challenge]
    H -->|failed| Z
    H -->|verified| J[5. Update password]
    J -->|failed| Z
    J -->|updated| Y[6. Finalize<br/>status: completed]
    Y --> N([End])
    Z --> N
```

## State, privacy, and implementation notes

- `request_id` is deterministic: it is the first 12 hexadecimal characters of SHA-256 over the original task. It is a correlation identifier, not a security token.
- The generic response is used after initial validation and account lookup to avoid explicitly confirming account existence.
- Password-format validation exists only in the browser UI: at least 8 characters and at least one digit. The backend and direct API do not enforce this rule, so clients can bypass it. This is acceptable only for the requested testing setup; production systems must enforce password policy server-side.
- The testing workflow does not invalidate existing sessions or send a password-change notification. Production identity systems commonly require both controls after a credential change.
- Workflow state is supplied by the browser when resuming. There is no signed server-side workflow session, durable state store, authorization layer, or ownership check in this demo.
- Audit entries include timestamps, request IDs, step names, statuses, and reasons. Sensitive top-level state fields are sanitized from HTTP responses, but production logging and gateway telemetry would require their own redaction controls.

## Key source files

| File | Responsibility |
| --- | --- |
| `src/ai_agent_workflow/workflow.py` | Five missing nodes, four missing routes, provided finalizer, graph wiring, pause/resume, and event helpers |
| `src/ai_agent_workflow/state.py` | `AgentState` schema |
| `src/ai_agent_workflow/gateway.py` | Deterministic mock behavior and LiteLLM adapter |
| `src/ai_agent_workflow/prompts.py` | Per-step system prompts and expected JSON shapes |
| `src/ai_agent_workflow/registry.py` | Public workflow metadata plus start/resume dispatch |
| `src/ai_agent_workflow/app.py` | HTTP endpoints and response sanitization |
| `src/ai_agent_workflow/static/app.js` | Browser timeline and pause/resume form |
| `tests/test_workflow.py` | Success, pause/resume, and deterministic failure-path coverage |
