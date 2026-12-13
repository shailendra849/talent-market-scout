"""LangGraph node implementations for Phase 3 Talent Market Scout workflow."""

from collections.abc import Callable
from datetime import datetime, timezone
import json
import re
from typing import Any, TypeVar

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import BaseModel

from app.analysis import (
    DEFAULT_BATCH_SIZE,
    aggregate_batch_skills,
    analyze_compensation,
    analyze_demand,
    build_deterministic_insights,
    build_recommendations,
    create_posting_batches,
    determine_hiring_outlook,
)
from app.config import ConfigurationError, Settings, get_settings
from app.export import render_report_markdown
from app.prompts import (
    REPORT_SYNTHESIS_SYSTEM_PROMPT,
    SEARCH_AGENT_SYSTEM_PROMPT,
    SKILL_EXTRACTION_SYSTEM_PROMPT,
    build_report_synthesis_prompt,
    build_search_agent_user_prompt,
    build_skill_extraction_prompt,
)
from app.schemas import (
    BatchSkillExtractionResult,
    CompensationAnalysis,
    JobPosting,
    MarketDemandAnalysis,
    NarrativeSynthesisResult,
    PostingSkillExtraction,
    RunNotes,
    SearchPlan,
    SkillInsight,
    TalentMarketBrief,
)
from app.state import MAX_SEARCH_ATTEMPTS, ScoutState
from app.tools import adzuna_job_search, deduplicate_job_postings

TModel = TypeVar("TModel", bound=BaseModel)

LLMFactory = Callable[[], BaseChatModel]

_GENERIC_ROLES = {
    "engineer",
    "developer",
    "programmer",
    "analyst",
    "manager",
    "consultant",
    "specialist",
    "architect",
    "designer",
    "intern",
    "associate",
    "lead",
}

_BROAD_LOCATIONS = {
    "india",
    "usa",
    "us",
    "united states",
    "uk",
    "united kingdom",
    "texas",
    "california",
    "new york",
    "florida",
    "maharashtra",
    "karnataka",
    "tamil nadu",
    "telangana",
}

_SENIORITY_KEYWORDS = ("junior", "mid-level", "mid", "senior", "staff", "principal", "lead")
_EMPLOYMENT_KEYWORDS = {
    "full-time": "full_time",
    "full time": "full_time",
    "part-time": "part_time",
    "part time": "part_time",
    "contract": "contract",
    "permanent": "permanent",
}
_WORK_MODE_KEYWORDS = ("remote", "hybrid", "onsite", "on-site")


def build_gemini_chat_model(settings: Settings | None = None) -> ChatGoogleGenerativeAI:
    """Initialize the Gemini chat model from centralized configuration."""
    active_settings = settings or get_settings()
    active_settings.validate_gemini()
    return ChatGoogleGenerativeAI(
        model=active_settings.google_model,
        google_api_key=active_settings.google_api_key,
        temperature=0,
    )


def _clean_optional_str(value: Any) -> str | None:
    """Normalize a string value; return None if blank."""
    if value is None:
        return None
    cleaned = re.sub(r"\s+", " ", str(value)).strip()
    return cleaned or None


def _parse_request_text(raw_request: str) -> dict[str, str | None]:
    """Extract role, location, seniority, employment_type, and work_mode from text."""
    text = _clean_optional_str(raw_request) or ""
    lowered = text.lower()

    seniority = next((kw.title() for kw in _SENIORITY_KEYWORDS if re.search(rf"\b{re.escape(kw)}\b", lowered)), None)
    employment_type = next(
        (norm for kw, norm in _EMPLOYMENT_KEYWORDS.items() if kw in lowered),
        None,
    )
    work_mode = next((kw for kw in _WORK_MODE_KEYWORDS if kw in lowered), None)

    # Strip trailing preference clauses only for splitting role & location cleanly
    core = text
    for sep in (",", " in ", " - ", " at "):
        if sep in core:
            parts = [p.strip() for p in core.split(sep, 1)]
            role_part = _clean_optional_str(parts[0])
            loc_part = _clean_optional_str(parts[1]) if len(parts) > 1 else None
            # Remove trailing employment/work-mode tokens from location if comma-separated
            if loc_part:
                loc_part = re.sub(
                    r"\b(full[- ]time|part[- ]time|contract|permanent|remote|hybrid|on[- ]site)\b",
                    "",
                    loc_part,
                    flags=re.IGNORECASE,
                ).strip(" ,-") or None
            return {
                "job_title": role_part,
                "location": loc_part,
                "seniority": seniority,
                "employment_type": employment_type,
                "work_mode": work_mode,
            }

    return {
        "job_title": _clean_optional_str(core),
        "location": None,
        "seniority": seniority,
        "employment_type": employment_type,
        "work_mode": work_mode,
    }


def _is_role_ambiguous(job_title: str | None) -> bool:
    """Return True when the role is missing or too generic to search reliably."""
    if not job_title:
        return True
    normalized = re.sub(r"[^a-z\s]", "", job_title.lower()).strip()
    if not normalized:
        return True
    tokens = [t for t in normalized.split() if t not in _SENIORITY_KEYWORDS]
    if not tokens:
        return True
    return len(tokens) == 1 and tokens[0] in _GENERIC_ROLES


def _is_location_ambiguous(location: str | None, work_mode: str | None = None) -> bool:
    """Return True when the location is missing or overly broad (state/country)."""
    if not location:
        return work_mode != "remote"
    normalized = re.sub(r"\s+", " ", location.lower()).strip()
    return normalized in _BROAD_LOCATIONS


def intake_node(state: ScoutState) -> dict[str, Any]:
    """Parse and validate the incoming hiring request."""
    parsed = _parse_request_text(state.get("original_request", ""))

    job_title = _clean_optional_str(state.get("job_title")) or parsed["job_title"]
    location = _clean_optional_str(state.get("location")) or parsed["location"]
    seniority = _clean_optional_str(state.get("seniority")) or parsed["seniority"]
    employment_type = _clean_optional_str(state.get("employment_type")) or parsed["employment_type"]
    work_mode = _clean_optional_str(state.get("work_mode")) or parsed["work_mode"]

    role_ambiguous = _is_role_ambiguous(job_title)
    location_ambiguous = _is_location_ambiguous(location, work_mode)
    is_clear = not role_ambiguous and not location_ambiguous

    return {
        "job_title": job_title,
        "location": location,
        "seniority": seniority,
        "employment_type": employment_type,
        "work_mode": work_mode,
        "is_request_clear": is_clear,
        "execution_status": "intake_validated",
    }


def _generate_clarification_questions(state: ScoutState) -> list[str]:
    """Build 1-3 targeted clarification questions based on missing/ambiguous fields."""
    questions: list[str] = []
    job_title = state.get("job_title")
    location = state.get("location")
    work_mode = state.get("work_mode")

    if not job_title:
        questions.append("What specific job title or role are you hiring for?")
    elif _is_role_ambiguous(job_title):
        questions.append(
            f"Which specialization or discipline do you mean for '{job_title}' "
            "(e.g., Software, Data, Civil, Mechanical)?"
        )

    if not location and work_mode != "remote":
        questions.append("Which city or target location should we search for this role?")
    elif location and _is_location_ambiguous(location, work_mode):
        questions.append(
            f"Do you mean all of {location} or a specific city within {location}?"
        )

    if len(questions) < 3 and not state.get("seniority"):
        questions.append(
            "Do you have a preferred seniority level (e.g., Junior, Mid-level, Senior)?"
        )

    return questions[:3]


def clarification_node(state: ScoutState) -> dict[str, Any]:
    """Pause execution via LangGraph ``interrupt()`` to collect user clarification."""
    from langgraph.types import interrupt

    questions = _generate_clarification_questions(state)
    answers = interrupt(
        {
            "questions": questions,
            "original_request": state["original_request"],
            "current_job_title": state.get("job_title"),
            "current_location": state.get("location"),
        }
    )
    return {
        "clarification_questions": questions,
        "clarification_answers": answers,
        "execution_status": "clarification_received",
    }


def apply_clarification_node(state: ScoutState) -> dict[str, Any]:
    """Apply resumed clarification answers to the graph state gracefully."""
    answers = state.get("clarification_answers")
    job_title = state.get("job_title")
    location = state.get("location")
    seniority = state.get("seniority")
    additional_preferences = state.get("additional_preferences")

    if isinstance(answers, dict):
        if _clean_optional_str(answers.get("job_title")):
            job_title = _clean_optional_str(answers.get("job_title"))
        elif _clean_optional_str(answers.get("role")):
            job_title = _clean_optional_str(answers.get("role"))

        if _clean_optional_str(answers.get("location")):
            location = _clean_optional_str(answers.get("location"))

        if _clean_optional_str(answers.get("seniority")):
            seniority = _clean_optional_str(answers.get("seniority"))

        extra_notes = [
            f"{k}: {v}"
            for k, v in answers.items()
            if k not in {"job_title", "role", "location", "seniority"}
            and _clean_optional_str(v)
        ]
        if extra_notes:
            combined_extra = "; ".join(extra_notes)
            additional_preferences = (
                f"{additional_preferences}; {combined_extra}"
                if additional_preferences
                else combined_extra
            )
    elif isinstance(answers, str):
        cleaned_answer = _clean_optional_str(answers)
        if cleaned_answer:
            parsed = _parse_request_text(cleaned_answer)
            if _is_role_ambiguous(job_title) and parsed["job_title"]:
                job_title = parsed["job_title"]
            if (_is_location_ambiguous(location, state.get("work_mode")) or not location) and parsed["location"]:
                location = parsed["location"]
            if not seniority and parsed["seniority"]:
                seniority = parsed["seniority"]
            additional_preferences = (
                f"{additional_preferences}; {cleaned_answer}"
                if additional_preferences
                else cleaned_answer
            )

    if not job_title:
        job_title = _clean_optional_str(state["original_request"]) or "Software Engineer"

    return {
        "job_title": job_title,
        "location": location,
        "seniority": seniority,
        "additional_preferences": additional_preferences,
        "clarification_completed": True,
        "is_request_clear": True,
        "execution_status": "clarified",
    }


def _build_title_variants(job_title: str, seniority: str | None) -> list[str]:
    """Generate ordered, non-fabricated title variants for bounded broadening."""
    variants: list[str] = [job_title]
    lowered = job_title.lower()

    # Strip seniority prefix as a broader fallback
    stripped = re.sub(
        r"^(junior|mid[- ]level|senior|staff|principal|lead)\s+",
        "",
        job_title,
        flags=re.IGNORECASE,
    ).strip()
    if stripped and stripped.lower() != lowered:
        variants.append(stripped)

    if "analyst" in lowered and "business analyst" not in lowered:
        variants.append(stripped.replace("Analyst", "Specialist") if "Analyst" in stripped else f"{stripped} Specialist")
    elif "engineer" in lowered:
        variants.append(re.sub(r"\bEngineer\b", "Developer", stripped or job_title, flags=re.IGNORECASE))
    elif "developer" in lowered:
        variants.append(re.sub(r"\bDeveloper\b", "Engineer", stripped or job_title, flags=re.IGNORECASE))
    else:
        variants.append(f"{stripped or job_title} Specialist")

    if seniority and seniority.lower() not in lowered:
        variants.append(f"{seniority} {job_title}")

    deduped: list[str] = []
    seen: set[str] = set()
    for v in variants:
        cleaned = _clean_optional_str(v)
        if cleaned and cleaned.lower() not in seen:
            seen.add(cleaned.lower())
            deduped.append(cleaned)
    return deduped


def search_planning_node(state: ScoutState) -> dict[str, Any]:
    """Create a structured SearchPlan and seed the tool-calling agent prompt."""
    primary_title = _clean_optional_str(state.get("job_title")) or _clean_optional_str(
        state["original_request"]
    ) or "Software Engineer"
    location = _clean_optional_str(state.get("location"))
    title_variants = _build_title_variants(primary_title, state.get("seniority"))

    plan = SearchPlan(
        primary_title=primary_title,
        title_variants=title_variants,
        location=location,
        seniority=state.get("seniority"),
        employment_type=state.get("employment_type"),
        target_postings=state["target_postings"],
        results_per_page=state["results_per_page"],
        strategy=(
            f"Query Adzuna India for '{primary_title}' "
            f"in '{location or 'all locations'}' aiming for at least "
            f"{state['target_postings']} unique postings, with up to 2 broadened "
            "fallback attempts if needed."
        ),
    )

    prompt_msg = HumanMessage(
        content=build_search_agent_user_prompt(
            job_title=plan.primary_title,
            location=plan.location,
            results_per_page=plan.results_per_page,
            attempt=1,
            max_attempts=MAX_SEARCH_ATTEMPTS,
            title_variants=plan.title_variants,
            strategy=plan.strategy,
        )
    )

    return {
        "search_plan": plan.model_dump(mode="json"),
        "search_title_variants": plan.title_variants,
        "search_location": plan.location,
        "execution_status": "search_planned",
        "messages": [prompt_msg],
    }


def make_search_agent_node(
    llm_factory: LLMFactory | None = None,
) -> Callable[[ScoutState], dict[str, Any]]:
    """Build the Gemini tool-calling node bound to ``adzuna_job_search``."""
    factory = llm_factory or build_gemini_chat_model

    def search_agent_node(state: ScoutState) -> dict[str, Any]:
        try:
            llm = factory()
        except ConfigurationError as exc:
            return {
                "error_message": (
                    f"Live Gemini execution unavailable: {exc}"
                ),
                "execution_status": "error",
                "search_complete": True,
            }

        llm_with_tools = llm.bind_tools([adzuna_job_search])
        invocation_messages = [
            SystemMessage(content=SEARCH_AGENT_SYSTEM_PROMPT),
            *state["messages"],
        ]

        try:
            response = llm_with_tools.invoke(invocation_messages)
        except Exception as exc:  # noqa: BLE001 - surface safe runtime error
            return {
                "error_message": (
                    f"Gemini model invocation failed ({exc.__class__.__name__})."
                ),
                "execution_status": "error",
                "search_complete": True,
            }

        if not isinstance(response, AIMessage):
            response = AIMessage(content=str(response))

        next_attempt = state["search_attempts"] + (1 if response.tool_calls else 0)
        return {
            "messages": [response],
            "search_attempts": next_attempt,
            "execution_status": "searching" if response.tool_calls else state["execution_status"],
        }

    return search_agent_node


def _parse_tool_message_payload(msg: ToolMessage) -> dict[str, Any]:
    """Parse JSON or dict content from a LangChain ``ToolMessage``."""
    content = msg.content
    if isinstance(content, dict):
        return content
    if isinstance(content, str):
        try:
            parsed = json.loads(content)
            if isinstance(parsed, dict):
                return parsed
        except ValueError:
            return {"error": content, "postings": []}
    return {"error": "Unsupported tool message format.", "postings": []}


def collect_jobs_node(state: ScoutState) -> dict[str, Any]:
    """Collect, validate, merge, and deduplicate postings from recent tool calls."""
    trailing_tool_messages: list[ToolMessage] = []
    for msg in reversed(state["messages"]):
        if isinstance(msg, ToolMessage):
            trailing_tool_messages.append(msg)
        else:
            break
    trailing_tool_messages.reverse()

    new_postings: list[JobPosting] = []
    raw_batch_count = 0
    new_errors: list[str] = []
    history_entries: list[dict[str, Any]] = []

    for tool_msg in trailing_tool_messages:
        payload = _parse_tool_message_payload(tool_msg)
        if payload.get("error"):
            err_text = str(payload["error"])
            new_errors.append(err_text)
            history_entries.append(
                {
                    "attempt": state["search_attempts"],
                    "query": payload.get("query"),
                    "location": payload.get("location"),
                    "retrieved": 0,
                    "error": err_text,
                }
            )
            continue

        raw_list = payload.get("postings") or []
        raw_batch_count += len(raw_list)
        for item in raw_list:
            new_postings.append(JobPosting.model_validate(item))

        history_entries.append(
            {
                "attempt": state["search_attempts"],
                "query": payload.get("query"),
                "location": payload.get("location"),
                "retrieved": len(raw_list),
                "total_available": payload.get("total_available"),
            }
        )

    merged = deduplicate_job_postings([*state["collected_jobs"], *new_postings])
    unique_count = len(merged)
    enough = unique_count >= state["target_postings"]

    return {
        "collected_jobs": merged,
        "total_retrieved": state["total_retrieved"] + raw_batch_count,
        "unique_postings_count": unique_count,
        "search_history": [*state["search_history"], *history_entries],
        "search_errors": [*state["search_errors"], *new_errors],
        "enough_postings": enough,
        "execution_status": "collected",
    }


def broaden_search_node(state: ScoutState) -> dict[str, Any]:
    """Prepare a broadened query variant for the next bounded search attempt."""
    variants = state.get("search_title_variants") or [
        state.get("job_title") or state["original_request"]
    ]
    next_attempt = state["search_attempts"] + 1
    variant_index = min(next_attempt - 1, len(variants) - 1)
    next_title = variants[variant_index]

    # On the final attempt (attempt 3), widen location to country-wide if still short
    next_location = None if next_attempt >= MAX_SEARCH_ATTEMPTS else state.get("search_location")

    prompt_msg = HumanMessage(
        content=build_search_agent_user_prompt(
            job_title=next_title,
            location=next_location,
            results_per_page=state["results_per_page"],
            attempt=next_attempt,
            max_attempts=MAX_SEARCH_ATTEMPTS,
            title_variants=variants,
            strategy=(
                f"Previous attempts yielded {state['unique_postings_count']} unique postings "
                f"(target: {state['target_postings']}). Broaden search using '{next_title}' "
                f"in '{next_location or 'India (all locations)'}'."
            ),
        )
    )

    return {
        "search_location": next_location,
        "execution_status": f"broadening_attempt_{next_attempt}",
        "messages": [prompt_msg],
    }


def completion_node(state: ScoutState) -> dict[str, Any]:
    """Finalize Phase 3 retrieval and preserve postings and sample caveats."""
    if state.get("error_message"):
        return {
            "search_complete": True,
            "execution_status": "error",
        }

    if state.get("enough_postings"):
        return {
            "search_complete": True,
            "execution_status": "completed",
        }

    return {
        "search_complete": True,
        "execution_status": "completed_insufficient_sample",
        "error_message": (
            f"Insufficient sample: collected {state['unique_postings_count']} unique "
            f"postings against target {state['target_postings']} after "
            f"{state['search_attempts']} search attempt(s)."
        ),
    }


def _invoke_structured_with_retry(
    llm: Any,
    schema: type[TModel],
    messages: list[Any],
    *,
    max_attempts: int = 2,
) -> TModel:
    """Invoke ``llm.with_structured_output(schema)`` with bounded retry."""
    if not hasattr(llm, "with_structured_output"):
        raise RuntimeError("Configured LLM does not support structured output.")

    structured_llm = llm.with_structured_output(schema)
    last_error: Exception | None = None
    for _ in range(max_attempts):
        try:
            result = structured_llm.invoke(messages)
            if isinstance(result, schema):
                return result
            return schema.model_validate(result)
        except Exception as exc:  # noqa: BLE001 - bounded retry on malformed LLM output
            last_error = exc
    assert last_error is not None
    raise last_error


def make_analyze_market_node(
    llm_factory: LLMFactory | None = None,
    *,
    batch_size: int = DEFAULT_BATCH_SIZE,
) -> Callable[[ScoutState], dict[str, Any]]:
    """Build the Phase 4 node for demand, compensation, and batched skill analysis."""
    factory = llm_factory or build_gemini_chat_model

    def analyze_market_node(state: ScoutState) -> dict[str, Any]:
        postings = state.get("collected_jobs") or []
        demand = analyze_demand(postings)
        compensation = analyze_compensation(
            postings,
            expected_currency=state.get("currency") or "INR",
            expected_period="annual",
        )

        analysis_errors: list[str] = list(state.get("analysis_errors") or [])
        batches = create_posting_batches(postings, batch_size=batch_size)
        extracted_records: list[PostingSkillExtraction] = []
        batches_processed = 0
        empty_desc_count = 0

        llm: Any = None
        if batches:
            try:
                llm = factory()
            except ConfigurationError as exc:
                analysis_errors.append(
                    f"Skill extraction skipped (Gemini unavailable: {exc})."
                )

        for batch_index, batch in enumerate(batches, start=1):
            batch_inputs: list[tuple[str, str, str]] = []
            for pid, posting in batch:
                if not posting.description or not posting.description.strip():
                    empty_desc_count += 1
                    continue
                batch_inputs.append((pid, posting.title, posting.description))

            batches_processed += 1
            if not batch_inputs or llm is None:
                continue

            prompt = build_skill_extraction_prompt(batch_inputs)
            try:
                batch_result = _invoke_structured_with_retry(
                    llm,
                    BatchSkillExtractionResult,
                    [
                        SystemMessage(content=SKILL_EXTRACTION_SYSTEM_PROMPT),
                        HumanMessage(content=prompt),
                    ],
                )
                allowed_ids = {pid for pid, _, _ in batch_inputs}
                for item in batch_result.extractions:
                    if item.job_id in allowed_ids:
                        extracted_records.append(item)
            except Exception as exc:  # noqa: BLE001 - preserve failed batch error
                analysis_errors.append(
                    f"Skill extraction batch {batch_index} failed ({exc.__class__.__name__})."
                )

        if empty_desc_count > 0:
            analysis_errors.append(
                f"{empty_desc_count} posting(s) had empty or missing descriptions and were excluded from skill extraction."
            )

        analysed_for_skills = max(0, demand.total_postings - empty_desc_count)
        skill_insights = aggregate_batch_skills(
            extracted_records,
            total_analysed_postings=analysed_for_skills if analysed_for_skills > 0 else demand.total_postings,
        )

        return {
            "demand_analysis": demand.model_dump(mode="json"),
            "compensation_analysis": compensation.model_dump(mode="json"),
            "skill_insights": [s.model_dump(mode="json") for s in skill_insights],
            "analysis_batches_processed": batches_processed,
            "analysis_errors": analysis_errors,
        }

    return analyze_market_node


def _format_answers_summary(answers: dict[str, str] | str | None) -> str | None:
    """Format clarification answers for RunNotes without inventing values."""
    if answers is None:
        return None
    if isinstance(answers, str):
        return answers.strip() or None
    if isinstance(answers, dict):
        parts = [f"{k}={v}" for k, v in answers.items() if str(v).strip()]
        return "; ".join(parts) if parts else None
    return str(answers)


def make_generate_report_node(
    llm_factory: LLMFactory | None = None,
) -> Callable[[ScoutState], dict[str, Any]]:
    """Build the Phase 4 node validating and rendering ``TalentMarketBrief``."""
    factory = llm_factory or build_gemini_chat_model

    def generate_report_node(state: ScoutState) -> dict[str, Any]:
        demand = MarketDemandAnalysis.model_validate(
            state.get("demand_analysis") or analyze_demand(state.get("collected_jobs") or []).model_dump(mode="json")
        )
        compensation = CompensationAnalysis.model_validate(
            state.get("compensation_analysis")
            or analyze_compensation(state.get("collected_jobs") or []).model_dump(mode="json")
        )
        skills = [SkillInsight.model_validate(s) for s in (state.get("skill_insights") or [])]

        role = state.get("job_title") or state.get("original_request") or "Target Role"
        location = state.get("search_location") or state.get("location")
        search_attempts = state.get("search_attempts", 0)

        outlook = determine_hiring_outlook(
            demand=demand,
            compensation=compensation,
            search_attempts=search_attempts,
        )
        recommendations = build_recommendations(
            suggested_job_title=role,
            compensation=compensation,
            skills=skills,
        )
        insights = build_deterministic_insights(
            demand=demand,
            compensation=compensation,
            skills=skills,
        )

        # Deterministic grounded fallback narrative
        comp_phrase = (
            f"Median comparable salary is {compensation.currency} {compensation.median_salary:,.0f} ({compensation.salary_period})."
            if compensation.median_salary is not None
            else "Comparable salary statistics are unavailable due to insufficient disclosed data."
        )
        summary_text = (
            f"Analysis of {demand.total_postings} unique {role} posting(s) in "
            f"{location or 'India (all locations)'} indicates a {outlook.category} market. "
            f"{comp_phrase}"
        )

        analysis_errors = list(state.get("analysis_errors") or [])
        try:
            llm = factory()
            synth_prompt = build_report_synthesis_prompt(
                role=role,
                location=location,
                demand_json=demand.model_dump_json(),
                compensation_json=compensation.model_dump_json(),
                skills_json=json.dumps([s.model_dump(mode="json") for s in skills[:5]]),
                outlook_category=outlook.category,
                outlook_reason=outlook.reason,
            )
            synthesis = _invoke_structured_with_retry(
                llm,
                NarrativeSynthesisResult,
                [
                    SystemMessage(content=REPORT_SYNTHESIS_SYSTEM_PROMPT),
                    HumanMessage(content=synth_prompt),
                ],
            )
            summary_text = synthesis.summary
            recommendations = recommendations.model_copy(
                update={"recommendations_reasoning": synthesis.recommendations_reasoning}
            )
            outlook = outlook.model_copy(update={"reason": synthesis.outlook_reason})
        except Exception as exc:  # noqa: BLE001 - deterministic fallback on unavailable/malformed LLM
            analysis_errors.append(
                f"Narrative synthesis used deterministic fallback ({exc.__class__.__name__})."
            )

        limitations = [
            demand.source_coverage_note,
            *compensation.compensation_limitations,
            *analysis_errors,
            *(state.get("search_errors") or []),
        ]
        if state.get("execution_status") == "completed_insufficient_sample" and state.get("error_message"):
            limitations.append(str(state["error_message"]))

        run_notes = RunNotes(
            original_request=state.get("original_request", ""),
            questions_asked=list(state.get("clarification_questions") or []),
            answers_received=_format_answers_summary(state.get("clarification_answers")),
            postings_analysed=demand.total_postings,
            search_attempts=search_attempts,
            assumptions=[
                f"Recency window set to {demand.recency_window_days} days from runtime UTC timestamp.",
                "Adzuna India salaries assumed annual INR unless incompatible period/currency cues appear.",
                "Percentiles computed using inclusive linear interpolation.",
            ],
            limitations=limitations,
            data_sources=["Adzuna Jobs API (India)"],
        )

        brief = TalentMarketBrief(
            role=role,
            location=location,
            generated_at=datetime.now(timezone.utc),
            summary=summary_text,
            demand=demand,
            compensation=compensation,
            skills=skills,
            insights=insights,
            recommendations=recommendations,
            hiring_outlook=outlook,
            run_notes=run_notes,
        )

        return {
            "market_brief": brief.model_dump(mode="json"),
            "report_json": brief.model_dump_json(indent=2),
            "report_markdown": render_report_markdown(brief),
            "analysis_errors": analysis_errors,
        }

    return generate_report_node
