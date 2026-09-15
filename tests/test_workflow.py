from __future__ import annotations

from ai_agent_workflow.config import Settings
from ai_agent_workflow.workflow import (
    GENERIC_PUBLIC_MESSAGE,
    HUMAN_VERIFICATION_PROMPT,
    build_workflow,
    resume_workflow_process,
    run_agent,
    run_workflow,
    run_workflow_process,
    validate_resumable_state,
    workflow_status,
)


class FakeGateway:
    def complete_json(self, messages):
        system = messages[0]["content"].lower()
        if "validator" in system:
            return {"valid": True, "email": "alex@example.com", "reason": "ok"}
        if "identity service" in system:
            return {"found": True, "account_id": "acct_test", "reason": "ok"}
        if "mfa challenge verifier" in system:
            return {"verified": True, "reason": "ok"}
        if "password update service" in system:
            return {"updated": True, "reason": "ok"}
        return {}

    def complete(self, messages, *, json_mode=False):
        return "Final test answer"


def test_reset_password_workflow_returns_final_answer():
    graph = build_workflow(lambda: FakeGateway())

    result = graph.invoke(
        {
            "task": "Reset password for alex@example.com",
            "mfa_code": "123456",
            "new_password": "Str0ngTestPass!",
            "step_log": [],
        }
    )

    assert result["final_answer"] == "Final test answer"
    assert result["password_reset"] is True


def test_run_agent_uses_mock_gateway():
    result = run_agent(
        "Reset password for alex@example.com",
        settings=Settings(),
        human_inputs={"mfa_code": "123456", "new_password": "Str0ngTestPass!"},
    )

    assert "Mock reset password workflow result" in result
    assert "alex@example.com" in result


def test_mock_workflow_success_path_returns_structured_state():
    state = run_workflow(
        "Reset password for alex@example.com",
        settings=Settings(),
        human_inputs={"mfa_code": "123456", "new_password": "Str0ngTestPass!"},
    )

    assert state["public_message"] == GENERIC_PUBLIC_MESSAGE
    assert state["password_reset"] is True
    assert workflow_status(state) == "completed"
    assert state["error"] == ""
    assert len(state["step_log"]) == 5
    assert len(state["audit_log"]) == 6


def test_mock_workflow_pauses_for_human_input_after_account_lookup():
    state = run_workflow("Reset password for alex@example.com", settings=Settings())

    assert state["needs_human_input"] is True
    assert state["human_prompt"] == HUMAN_VERIFICATION_PROMPT
    assert workflow_status(state) == "needs_input"
    assert state["mfa_verified"] is False
    assert state["password_reset"] is False
    assert state["error"] == HUMAN_VERIFICATION_PROMPT
    assert len(state["step_log"]) == 3
    assert state.get("final_answer", "") == ""


def test_mock_workflow_pause_process_does_not_finalize():
    result = run_workflow_process("Reset password for alex@example.com", settings=Settings())

    assert result["state"]["needs_human_input"] is True
    assert result["state"].get("final_answer", "") == ""
    assert [event["node"] for event in result["process"]] == [
        "validate_request",
        "lookup_account",
        "collect_human_verification",
    ]


def test_resume_workflow_process_continues_from_human_verification():
    paused = run_workflow("Reset password for alex@example.com", settings=Settings())
    result = resume_workflow_process(
        paused,
        settings=Settings(),
        human_inputs={"mfa_code": "123456", "new_password": "Str0ngTestPass!"},
    )

    assert result["state"]["password_reset"] is True
    assert result["state"]["final_answer"]
    assert [event["node"] for event in result["process"]] == [
        "collect_human_verification",
        "verify_mfa_challenge",
        "update_password",
        "finalize",
    ]
    assert result["process"][0]["message"].startswith("3. Collect human verification: received")


def test_resume_workflow_process_rejects_non_waiting_state():
    state = run_workflow(
        "Reset password for alex@example.com",
        settings=Settings(),
        human_inputs={"mfa_code": "123456", "new_password": "Str0ngTestPass!"},
    )

    try:
        resume_workflow_process(
            state,
            settings=Settings(),
            human_inputs={"mfa_code": "123456", "new_password": "Str0ngTestPass!"},
        )
    except ValueError as exc:
        assert str(exc) == "Workflow is not waiting for human input."
    else:
        raise AssertionError("Expected completed workflow state to be rejected")


def test_validate_resumable_state_rejects_already_updated_state():
    try:
        validate_resumable_state({"needs_human_input": True, "password_reset": True})
    except ValueError as exc:
        assert str(exc) == "Workflow has already updated the password."
    else:
        raise AssertionError("Expected completed workflow state to be rejected")


def test_mock_workflow_process_returns_ordered_langgraph_steps():
    result = run_workflow_process(
        "Reset password for alex@example.com",
        settings=Settings(),
        human_inputs={"mfa_code": "123456", "new_password": "Str0ngTestPass!"},
    )
    process = result["process"]

    assert result["state"]["password_reset"] is True
    assert [event["node"] for event in process] == [
        "validate_request",
        "lookup_account",
        "collect_human_verification",
        "verify_mfa_challenge",
        "update_password",
        "finalize",
    ]
    assert process[2]["message"].startswith("3. Collect human verification: received")
    assert process[3]["message"].startswith("4. Verify MFA challenge: verified")


def test_mock_workflow_missing_email_stops_at_validation():
    state = run_workflow("Please help me", settings=Settings())

    assert state["request_valid"] is False
    assert state["public_message"] == "Enter a valid email address."
    assert state["error"] == "No email address was provided."
    assert state["step_log"] == ["1. Validate request: failed (No email address was provided.)"]


def test_mock_workflow_missing_account_uses_generic_public_response():
    state = run_workflow("Reset password for alex@missing.test", settings=Settings())

    assert state["account_found"] is False
    assert state["public_message"] == GENERIC_PUBLIC_MESSAGE
    assert state["error"] == "No matching mock account."
    assert len(state["step_log"]) == 2


def test_mock_workflow_mfa_failure_stops_before_password_update():
    state = run_workflow(
        "Reset password for alex@mfa-fail.test",
        settings=Settings(),
        human_inputs={"mfa_code": "123456", "new_password": "Str0ngTestPass!"},
    )

    assert state["mfa_verified"] is False
    assert state["password_reset"] is False
    assert state["error"] == "MFA challenge failed. Use mock code 123456."
    assert len(state["step_log"]) == 4


def test_mock_workflow_wrong_mfa_code_stops_before_password_update():
    state = run_workflow(
        "Reset password for alex@example.com",
        settings=Settings(),
        human_inputs={"mfa_code": "000000", "new_password": "Str0ngTestPass!"},
    )

    assert state["needs_human_input"] is False
    assert state["mfa_verified"] is False
    assert state["password_reset"] is False
    assert state["error"] == "MFA challenge failed. Use mock code 123456."
    assert len(state["step_log"]) == 4
