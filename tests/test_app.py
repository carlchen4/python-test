from __future__ import annotations

from ai_agent_workflow.app import (
    _parse_workflow_action,
    _public_process,
    _sanitize_state,
)
from ai_agent_workflow.workflow import workflow_status


def test_sanitize_state_removes_human_secrets():
    payload = {
        "mfa_code": "123456",
        "new_password": "Str0ngTestPass!",
        "password": "Str0ngTestPass!",
        "human_inputs": {"mfa_code": "123456"},
        "nested": [{"new_password": "secret"}, {"safe": "value"}],
    }

    sanitized = _sanitize_state(payload)

    assert "mfa_code" not in sanitized
    assert "new_password" not in sanitized
    assert "password" not in sanitized
    assert "human_inputs" not in sanitized
    assert sanitized["nested"] == [{}, {"safe": "value"}]


def test_waiting_public_process_hides_finalize():
    state = {"needs_human_input": True}
    process = [
        {"node": "collect_human_verification", "status": "waiting"},
        {"node": "finalize", "status": "needs_input"},
    ]

    assert workflow_status(state) == "needs_input"
    assert _public_process(process, state) == [
        {"node": "collect_human_verification", "status": "waiting"}
    ]


def test_parse_workflow_action_handles_supported_routes():
    assert _parse_workflow_action("/api/workflows/reset-password/start") == (
        "reset-password",
        "start",
    )
    assert _parse_workflow_action("/api/workflows/reset-password/resume?x=1") == (
        "reset-password",
        "resume",
    )
    assert _parse_workflow_action("/api/workflows/reset-password/missing") is None
