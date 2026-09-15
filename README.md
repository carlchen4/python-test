# AI Agent Workflow Coding Test

This is a Python 3.12 coding-test starter for implementing a reset-password agent with LangGraph.
The application shell, mock LLM gateway, web UI, API, CLI, state schema, graph wiring, and acceptance
tests are provided. Reset-password steps 1–5 and their conditional route functions are intentionally
absent; the finalization step, graph registration, and runners are provided.

Candidates should start with [CANDIDATE_TASK.md](CANDIDATE_TASK.md), follow its workflow chart, and
implement the complete flow in `src/ai_agent_workflow/workflow.py`. A deeper behavioral reference is
available in [docs/RESET_PASSWORD_WORKFLOW.md](docs/RESET_PASSWORD_WORKFLOW.md).

## What is intentionally missing

Candidates must create these node functions inside `build_workflow()`:

1. `validate_request`
2. `lookup_account`
3. `collect_human_verification`
4. `verify_mfa_challenge`
5. `update_password`

Step 6, `finalize`, is already implemented and must remain available to summarize both successful
and stopped workflow paths.

The four `route_after_*` functions are also absent. Candidates must create them by following the
branch labels in the workflow chart. Until those functions exist, building the workflow is expected
to fail because graph registration deliberately references undefined names.

The initial test run is expected to fail on workflow acceptance tests until these steps are
implemented. Infrastructure and security-sanitization tests should continue to pass.

## Setup

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
```

The default configuration uses the deterministic mock gateway and needs no credentials. Optionally
copy `.env.example` to `.env` when experimenting with configuration.

## Run the checks

```bash
pytest
ruff check src tests
ruff format --check src tests
```

## Run the web UI

After implementing the workflow:

```bash
agent-workflow-web
```

Open `http://127.0.0.1:8000`, start the default reset task, then resume it with mock MFA code
`123456` and an eight-character password such as `Test1234`. The browser requires at least eight
characters and at least one number.

## Run the CLI

```bash
agent-workflow "Reset password for alex@example.com" \
  --mfa-code 123456 \
  --new-password "Test1234"
```

## Project layout

```text
src/ai_agent_workflow/
  workflow.py   Candidate implementation area
  state.py      Shared workflow-state schema
  prompts.py    Gateway prompt contracts
  gateway.py    Deterministic mock and optional LiteLLM adapters
  registry.py   Workflow metadata and dispatch
  app.py        HTTP server, routes, and response sanitization
  cli.py        Command-line interface
  static/       Browser UI
tests/          Executable acceptance specification
docs/           Detailed step and flow reference
```
