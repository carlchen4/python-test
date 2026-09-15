"""LangGraph state schema."""

from __future__ import annotations

from typing import Any, TypedDict


class AgentState(TypedDict, total=False):
    """State passed through the reset password workflow."""

    task: str
    request_id: str
    human_inputs: dict[str, str]
    email: str
    account_id: str
    request_valid: bool
    account_found: bool
    mfa_verified: bool
    password_reset: bool
    public_message: str
    needs_human_input: bool
    human_prompt: str
    mfa_code: str
    new_password: str
    step_log: list[str]
    audit_log: list[dict[str, Any]]
    error: str
    final_answer: str
