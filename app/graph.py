"""LangGraph StateGraph assembly, routing, checkpointing, and runner helpers."""

from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode
from langgraph.types import Command

from app.nodes import (
    LLMFactory,
    apply_clarification_node,
    broaden_search_node,
    clarification_node,
    collect_jobs_node,
    completion_node,
    intake_node,
    make_analyze_market_node,
    make_generate_report_node,
    make_search_agent_node,
    search_planning_node,
)
from app.state import MAX_SEARCH_ATTEMPTS, ScoutState, create_initial_state
from app.tools import adzuna_job_search


def route_after_intake(state: ScoutState) -> str:
    """Decision 1: route clear requests to planning, unclear ones to clarification."""
    if state.get("is_request_clear") or state.get("clarification_completed"):
        return "search_planning_node"
    return "clarification_node"


def route_after_search_agent(state: ScoutState) -> str:
    """Route to ToolNode when the LLM emitted tool calls, else collect/finish."""
    if state.get("error_message"):
        return "completion_node"
    messages = state.get("messages") or []
    if messages:
        last_msg = messages[-1]
        if getattr(last_msg, "tool_calls", None):
            return "tool_node"
    return "collect_jobs_node"


def route_after_collect(state: ScoutState) -> str:
    """Decision 2: complete when target met or max attempts reached; else broaden."""
    if state.get("error_message"):
        return "completion_node"
    if state.get("enough_postings"):
        return "completion_node"
    if state.get("search_attempts", 0) < MAX_SEARCH_ATTEMPTS:
        return "broaden_search_node"
    return "completion_node"


def route_after_completion(state: ScoutState) -> str:
    """Proceed to Phase 4 analysis unless retrieval terminated with a fatal error."""
    if state.get("execution_status") == "error":
        return "end"
    return "analyze_market_node"


def build_graph(
    *,
    checkpointer: BaseCheckpointSaver | None = None,
    llm_factory: LLMFactory | None = None,
):
    """Build and compile the Talent Market Scout ``StateGraph`` (Phases 3 & 4)."""
    workflow = StateGraph(ScoutState)

    workflow.add_node("intake_node", intake_node)
    workflow.add_node("clarification_node", clarification_node)
    workflow.add_node("apply_clarification_node", apply_clarification_node)
    workflow.add_node("search_planning_node", search_planning_node)
    workflow.add_node("search_agent_node", make_search_agent_node(llm_factory))
    workflow.add_node("tool_node", ToolNode([adzuna_job_search]))
    workflow.add_node("collect_jobs_node", collect_jobs_node)
    workflow.add_node("broaden_search_node", broaden_search_node)
    workflow.add_node("completion_node", completion_node)
    workflow.add_node("analyze_market_node", make_analyze_market_node(llm_factory))
    workflow.add_node("generate_report_node", make_generate_report_node(llm_factory))

    workflow.add_edge(START, "intake_node")
    workflow.add_conditional_edges(
        "intake_node",
        route_after_intake,
        {
            "search_planning_node": "search_planning_node",
            "clarification_node": "clarification_node",
        },
    )
    workflow.add_edge("clarification_node", "apply_clarification_node")
    workflow.add_edge("apply_clarification_node", "search_planning_node")
    workflow.add_edge("search_planning_node", "search_agent_node")
    workflow.add_conditional_edges(
        "search_agent_node",
        route_after_search_agent,
        {
            "tool_node": "tool_node",
            "collect_jobs_node": "collect_jobs_node",
            "completion_node": "completion_node",
        },
    )
    workflow.add_edge("tool_node", "collect_jobs_node")
    workflow.add_conditional_edges(
        "collect_jobs_node",
        route_after_collect,
        {
            "completion_node": "completion_node",
            "broaden_search_node": "broaden_search_node",
        },
    )
    workflow.add_edge("broaden_search_node", "search_agent_node")
    workflow.add_conditional_edges(
        "completion_node",
        route_after_completion,
        {
            "analyze_market_node": "analyze_market_node",
            "end": END,
        },
    )
    workflow.add_edge("analyze_market_node", "generate_report_node")
    workflow.add_edge("generate_report_node", END)

    active_checkpointer = checkpointer if checkpointer is not None else MemorySaver()
    return workflow.compile(checkpointer=active_checkpointer)


default_checkpointer = MemorySaver()
compiled_graph = build_graph(checkpointer=default_checkpointer)


def start_scout_session(
    request_text: str,
    *,
    thread_id: str,
    target_postings: int = 15,
    results_per_page: int = 20,
    graph: Any = None,
) -> dict[str, Any]:
    """Start a new scout session on ``thread_id`` using ``compiled_graph``."""
    active_graph = graph or compiled_graph
    initial_state = create_initial_state(
        request_text,
        target_postings=target_postings,
        results_per_page=results_per_page,
    )
    config = {"configurable": {"thread_id": thread_id}}
    return active_graph.invoke(initial_state, config=config)


def resume_scout_session(
    answers: dict[str, str] | str,
    *,
    thread_id: str,
    graph: Any = None,
) -> dict[str, Any]:
    """Resume an interrupted scout session on the same ``thread_id``."""
    active_graph = graph or compiled_graph
    config = {"configurable": {"thread_id": thread_id}}
    return active_graph.invoke(Command(resume=answers), config=config)
