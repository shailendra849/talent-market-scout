# Talent Market Scout Agent — Technical Write-Up

## A. Architecture
The **Talent Market Scout Agent** is built on an explicit LangGraph `StateGraph` (`app/graph.py`) backed by a typed `ScoutState` `TypedDict` (`app/state.py`) with LangGraph's `add_messages` reducer for tool-calling message history.

- **Intake & Planning:** `intake_node` parses the user's request (`original_request`) and evaluates role/location specificity. `search_planning_node` produces a Pydantic `SearchPlan` with configurable `target_postings` and ordered title variants.
- **Tool-Calling Retrieval Loop:** `search_agent_node` initializes Gemini via `app/config.py`, binds the LangChain `@tool` `adzuna_job_search` (`bind_tools`), and delegates execution to `ToolNode`. `collect_jobs_node` normalizes and deduplicates postings (`job_id` first, then normalized `(title, company, location)` fingerprint).
- **Conditional Routing & Bounded Retries:** `route_after_intake` routes clear requests directly to planning and ambiguous requests to clarification. `route_after_collect` routes to `completion_node` when `unique_postings_count >= target_postings`, or to `broaden_search_node` for at most **2 additional attempts** (`MAX_SEARCH_ATTEMPTS = 3` total).
- **Deterministic Analysis & Reporting:** `analyze_market_node` runs Python demand, recency, and compensation statistics (`app/analysis.py`) plus batched Gemini structured skill extraction (`batch_size=200`). `generate_report_node` computes evidence-based `High`/`Medium`/`Low` confidence tags and `HiringOutlook` (`Favourable`, `Competitive`, `Hard to fill`), validates `TalentMarketBrief` via Pydantic v2 (`app/schemas.py`), and exports matching JSON and Markdown (`app/export.py`).
- **Web UI & API Layer:** A FastAPI backend (`app/api_main.py`, `app/api/`) wraps `compiled_graph` with session management and CORS support, paired with a React + TypeScript + Vite frontend (`frontend/`) that renders live clarification pauses, insights dashboards, and downloadable JSON/Markdown briefs.

Why this structure: separating deterministic Python math from LLM tool calling and narrative synthesis prevents fabricated metrics while keeping control flow inspectable and testable.

## B. Human-in-the-Loop
When `intake_node` flags a missing or generic role (e.g., `"Engineer"`, `"Developer"`) or overly broad location (e.g., `"Texas"`), `route_after_intake` routes to `clarification_node`:
1. `clarification_node` generates 1–3 targeted questions and calls LangGraph `interrupt({"questions": questions, ...})`, pausing execution.
2. `MemorySaver` (`default_checkpointer`) persists the checkpoint under the caller's `thread_id`.
3. `resume_scout_session(answers, thread_id=...)` invokes `Command(resume=answers)` with the **same `thread_id`**, resuming from the exact checkpoint into `apply_clarification_node` and continuing to `search_planning_node`.

## C. Failure Modes & Limitations
- **Adzuna API Limits & Geography:** The integration targets the Adzuna India endpoint (`/v1/api/jobs/in/search/{page}`) with bounded pagination (`max_pages <= 5`, `results_per_page <= 50`). Searches for non-India locations (e.g., `"Austin, Texas"`) return zero results on the India endpoint and trigger bounded broadening.
- **Rate Limits & Transport Errors:** HTTP `401`/`403`, `429`, `5xx`, timeouts, and malformed JSON raise typed `AdzunaAPIError` subclasses and are captured in `search_errors` without crashing the graph.
- **Missing Job & Salary Data:** Missing company names, creation dates, descriptions, and salaries remain `None` (never treated as zero). Incompatible salary periods (hourly/monthly) and foreign currencies are excluded from comparable statistics.
- **Gemini Malformed Output:** Structured output calls use bounded retries (`max_attempts=2`) and fall back deterministically if malformed or unavailable.
- **Confidence & Sample Coverage:** Confidence thresholds are project-defined (`ConfidenceConfig`), and bounded API samples never represent the entire labour market.

## D. What's Next
- **Search Plan Approval Pause:** Add an optional `interrupt()` checkpoint after `search_planning_node` so recruiters can approve or edit title variants before API calls.
- **Parallel Batch Analysis:** Use LangGraph `Send` for parallel batch skill extraction at scale.
- **Persistent Store & Multi-Country Support:** Replace `MemorySaver` with a durable checkpointer (`SqliteSaver`/`PostgresSaver`) and LangGraph `Store` for cross-session preferences, and add multi-country Adzuna endpoint routing beyond India.
