"""Step-by-step reset password workflow for LangGraph."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from hashlib import sha256
from ai_agent_workflow.prompts import (VALIDATOR_SYSTEM, ACCOUNT_LOOKUP_SYSTEM, FINALIZER_SYSTEM, MFA_VERIFIER_SYSTEM, PASSWORD_UPDATE_SYSTEM)

try:
    from langgraph.graph import END, START, StateGraph
except ModuleNotFoundError:
    END = "__end__"
    START = "__start__"
    StateGraph = None

from ai_agent_workflow.config import Settings, load_settings
from ai_agent_workflow.gateway import Gateway, LiteLLMGateway, Message, MockLLMGateway
from ai_agent_workflow.prompts import (
    ACCOUNT_LOOKUP_SYSTEM,
    FINALIZER_SYSTEM,
    MFA_VERIFIER_SYSTEM,
    PASSWORD_UPDATE_SYSTEM,
    VALIDATOR_SYSTEM,
)
from ai_agent_workflow.state import AgentState

GatewayFactory = Callable[[], Gateway]
Node = Callable[[AgentState], AgentState]
ProcessEvent = dict[str, object]

GENERIC_PUBLIC_MESSAGE = (
    "If an account exists for that email, continue with the verification steps."
)
HUMAN_VERIFICATION_PROMPT = (
    "Enter MFA code and a new password with at least 8 characters and one number."
)


def _messages(system: str, user: str) -> list[Message]:
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def _request_id(task: str) -> str:
    digest = sha256(task.encode("utf-8")).hexdigest()[:12]
    return f"req_{digest}"


def _append_step(state: AgentState, message: str) -> list[str]:
    return [*state.get("step_log", []), message]


def _audit(state: AgentState, step: str, status: str, reason: str) -> list[dict[str, str]]:
    event = {
        "timestamp": datetime.now(UTC).isoformat(),
        "request_id": state.get("request_id", ""),
        "step": step,
        "status": status,
        "reason": reason,
    }
    return [*state.get("audit_log", []), event]


def _initial_state_with_inputs(task: str, human_inputs: dict[str, str]) -> AgentState:
    return {
        "task": task,
        "request_id": _request_id(task),
        "human_inputs": human_inputs,
        "email": "",
        "account_id": "",
        "request_valid": False,
        "account_found": False,
        "mfa_verified": False,
        "password_reset": False,
        "public_message": "",
        "needs_human_input": False,
        "human_prompt": "",
        "mfa_code": human_inputs.get("mfa_code", ""),
        "new_password": human_inputs.get("new_password", ""),
        "step_log": [],
        "audit_log": [],
        "error": "",
    }


def _process_event(node_name: str, state: AgentState) -> ProcessEvent:
    latest_step = state.get("step_log", [""])[-1] if state.get("step_log") else ""
    latest_audit = state.get("audit_log", [{}])[-1] if state.get("audit_log") else {}
    if node_name == "finalize":
        latest_step = (
            f"6. Finalize workflow: {latest_audit.get('status', 'completed')} "
            f"({latest_audit.get('reason', 'none')})"
        )
    return {
        "node": node_name,
        "status": latest_audit.get("status", "completed"),
        "message": latest_step or f"{node_name} completed",
        "error": state.get("error", ""),
        "state": dict(state),
    }


def _stream_process(graph, initial_state: AgentState) -> tuple[AgentState, list[ProcessEvent]]:
    current = dict(initial_state)
    process: list[ProcessEvent] = []

    for event in graph.stream(initial_state):
        for node_name, update in event.items():
            if isinstance(update, dict):
                current.update(update)
            process.append(_process_event(node_name, current))

    return current, process


def workflow_status(state: AgentState) -> str:
    """Return the public lifecycle status for a workflow state."""

    if state.get("needs_human_input"):
        return "needs_input"
    if state.get("password_reset"):
        return "completed"
    return "stopped"


def validate_resumable_state(state: AgentState) -> None:
    """Ensure a resume request starts from the expected human-in-the-loop pause."""

    if not state.get("needs_human_input"):
        raise ValueError("Workflow is not waiting for human input.")
    if state.get("password_reset"):
        raise ValueError("Workflow has already updated the password.")


def build_gateway(settings: Settings | None = None) -> Gateway:
    """Create the configured LLM gateway."""

    settings = settings or load_settings()
    if settings.gateway == "mock":
        return MockLLMGateway(model=settings.model)
    if settings.gateway != "litellm":
        raise ValueError(f"Unsupported LLM_GATEWAY: {settings.gateway}")

    return LiteLLMGateway(
        model=settings.model,
        api_base=settings.api_base,
        temperature=settings.temperature,
        timeout_seconds=settings.timeout_seconds,
    )


def build_workflow(
    gateway_factory: GatewayFactory | None = None,
    *,
    start_node: str = "validate_request",
):
    """Build and compile the reset password LangGraph workflow."""

    gateway_factory = gateway_factory or build_gateway

    def validate_request(state: AgentState) -> AgentState:
        result = gateway_factory().complete_json(_messages(VALIDATOR_SYSTEM, state.get("task", "")))

        valid = result.get("valid", False)
        reason = result.get("reason", "")
        status = "passed" if valid else "failed"

        return {
            "request_valid": valid,
            "email": result.get("email", "").strip().lower(),
            "public_message": GENERIC_PUBLIC_MESSAGE if valid else "Enter a valid email address.",
            "error": reason if not valid else "",
            "step_log": _append_step(state, f"1. Validate request: {status} ({reason or 'none'})"),
            "audit_log": _audit(state, "validate_request", status, reason or "none")
        }

    def route_after_validation(state: AgentState) -> str:
        return "lookup_account" if state.get("request_valid") else "finalize"

    def lookup_account(state: AgentState) -> AgentState:
        result = gateway_factory().complete_json(
            _messages(ACCOUNT_LOOKUP_SYSTEM, f"email={state['email']}")
        )
        found = result.get("found", False)
        reason = result.get("reason", "")
        status = "found" if found else "not_found"

        return {
            "account_found": found,
            "public_message": GENERIC_PUBLIC_MESSAGE,
            "account_id": result.get("account_id", ""),
            "error": reason if not found else "",
            "step_log": _append_step(state, f"2. Lookup account: {status} ({reason or 'none'})"),
            "audit_log": _audit(state, "lookup_account", status, reason or "none")
        }
    def route_after_account_lookup(state: AgentState) -> str:
        return "collect_human_verification" if state.get("account_found") else "finalize"

    def collect_human_verification(state: AgentState) -> AgentState:
        code = state.get("mfa_code", "").strip()
        password = state.get("new_password", "")
        complete = bool(code and password.strip())
        complete = complete and len(password) >= 8 and any(c.isdigit() for c in password)
        status = "received" if complete else "waiting"
        reason = "Verification inputs received." if complete else HUMAN_VERIFICATION_PROMPT
        return {
            "needs_human_input": not complete,
            "human_prompt": "" if complete else HUMAN_VERIFICATION_PROMPT,
            "error": "" if complete else HUMAN_VERIFICATION_PROMPT,
            "public_message": (
                GENERIC_PUBLIC_MESSAGE if complete
                else "Additional verification is required to continue."
            ),
            "step_log": _append_step(state, f"3. Collect human verification: {status}"),
            "audit_log": _audit(state, "collect_human_verification", status, reason),
        }

    def route_after_human_verification(state: AgentState) -> str:
        return END if state.get("needs_human_input") else "verify_mfa_challenge"

    def verify_mfa_challenge(state: AgentState) -> AgentState:
        payload = (
            f"email={state['email']}\naccount_id={state['account_id']}\n"
            f"mfa_code={state.get('mfa_code', '').strip()}"
        )
        result = gateway_factory().complete_json(_messages(MFA_VERIFIER_SYSTEM, payload))
        verified = result.get("verified") is True
        reason = result.get("reason", "")
        status = "verified" if verified else "failed"
        return {
            "mfa_verified": verified,
            "error": "" if verified else reason,
            "step_log": _append_step(state, f"4. Verify MFA challenge: {status} ({reason})"),
            "audit_log": _audit(state, "verify_mfa_challenge", status, reason),
        }

    def route_after_mfa_verification(state: AgentState) -> str:
        return "update_password" if state.get("mfa_verified") else "finalize"

    def update_password(state: AgentState) -> AgentState:
        payload = f"email={state['email']}\nmfa_verified={state.get('mfa_verified', False)}"
        result = gateway_factory().complete_json(_messages(PASSWORD_UPDATE_SYSTEM, payload))
        updated = result.get("updated") is True
        reason = result.get("reason", "")
        status = "updated" if updated else "failed"
        return {
            "password_reset": updated,
            "error": "" if updated else reason,
            "step_log": _append_step(state, f"5. Update password: {status} ({reason})"),
            "audit_log": _audit(state, "update_password", status, reason),
        }

    def finalize(state: AgentState) -> AgentState:
        """Step 6: summarize the terminal state and append the final audit event."""

        gateway = gateway_factory()
        status = workflow_status(state)
        summary = "\n".join(
            [
                f"Workflow status: {status}",
                f"Request ID: {state.get('request_id')}",
                f"Public response: {state.get('public_message')}",
                f"Needs human input: {state.get('needs_human_input')}",
                f"Human prompt: {state.get('human_prompt') or 'none'}",
                f"Email: {state.get('email') or 'not provided'}",
                f"Account: {state.get('account_id') or 'not found'}",
                f"MFA verified: {state.get('mfa_verified')}",
                f"Password reset: {state.get('password_reset')}",
                "",
                "Steps:",
                *state.get("step_log", []),
                "",
                f"Stop reason: {state.get('error') or 'none'}",
            ]
        )
        final_answer = gateway.complete(_messages(FINALIZER_SYSTEM, summary))
        return {
            "final_answer": final_answer,
            "audit_log": _audit(state, "finalize", status, state.get("error") or "none"),
        }

    nodes: dict[str, Node] = {
        "validate_request": validate_request,
        "lookup_account": lookup_account,
        "collect_human_verification": collect_human_verification,
        "verify_mfa_challenge": verify_mfa_challenge,
        "update_password": update_password,
        "finalize": finalize,
    }
    routes = {
        "validate_request": route_after_validation,
        "lookup_account": route_after_account_lookup,
        "collect_human_verification": route_after_human_verification,
        "verify_mfa_challenge": route_after_mfa_verification,
    }

    if StateGraph is None:
        return SimpleWorkflow(nodes=nodes, routes=routes, start_node=start_node)

    builder = StateGraph(AgentState)
    for name, node in nodes.items():
        builder.add_node(name, node)

    builder.add_edge(START, start_node)
    for node_name, route in routes.items():
        builder.add_conditional_edges(node_name, route)
    builder.add_edge("update_password", "finalize")
    builder.add_edge("finalize", END)

    return builder.compile()


def run_agent(
    task: str,
    *,
    settings: Settings | None = None,
    human_inputs: dict[str, str] | None = None,
) -> str:
    """Run the reset password workflow for a task and return the final answer."""

    return run_workflow(task, settings=settings, human_inputs=human_inputs).get("final_answer", "")


def run_workflow(
    task: str,
    *,
    settings: Settings | None = None,
    human_inputs: dict[str, str] | None = None,
) -> AgentState:
    """Run the reset password workflow and return the complete state."""

    settings = settings or load_settings()
    graph = build_workflow(lambda: build_gateway(settings))
    result = graph.invoke(_initial_state_with_inputs(task, human_inputs or {}))
    return result


def run_workflow_process(
    task: str,
    *,
    settings: Settings | None = None,
    human_inputs: dict[str, str] | None = None,
) -> dict[str, object]:
    """Run the workflow and return final state plus step-by-step process events."""

    settings = settings or load_settings()
    graph = build_workflow(lambda: build_gateway(settings))
    state, process = _stream_process(graph, _initial_state_with_inputs(task, human_inputs or {}))
    return {"state": state, "process": process}


def resume_workflow_process(
    paused_state: AgentState,
    *,
    settings: Settings | None = None,
    human_inputs: dict[str, str] | None = None,
) -> dict[str, object]:
    """Resume a paused reset password workflow after human verification is supplied."""

    settings = settings or load_settings()
    inputs = human_inputs or {}
    validate_resumable_state(paused_state)
    state: AgentState = {
        **paused_state,
        "human_inputs": inputs,
        "mfa_code": inputs.get("mfa_code", ""),
        "new_password": inputs.get("new_password", ""),
        "final_answer": "",
    }
    graph = build_workflow(lambda: build_gateway(settings), start_node="collect_human_verification")
    resumed_state, process = _stream_process(graph, state)
    return {"state": resumed_state, "process": process}


class SimpleWorkflow:
    """Fallback runner that mirrors the LangGraph reset password node order."""

    def __init__(
        self,
        *,
        nodes: dict[str, Node],
        routes: dict[str, Callable[[AgentState], str]],
        start_node: str,
    ) -> None:
        self._nodes = nodes
        self._routes = routes
        self._start_node = start_node

    def invoke(self, state: AgentState) -> AgentState:
        current = dict(state)
        node_name = self._start_node

        while True:
            current.update(self._nodes[node_name](current))
            if node_name == "finalize":
                return current
            node_name = self._routes.get(node_name, lambda _: "finalize")(current)
            if node_name == END:
                return current

    def stream(self, state: AgentState):
        current = dict(state)
        node_name = self._start_node

        while True:
            update = self._nodes[node_name](current)
            current.update(update)
            yield {node_name: update}
            if node_name == "finalize":
                return
            node_name = self._routes.get(node_name, lambda _: "finalize")(current)
            if node_name == END:
                return
