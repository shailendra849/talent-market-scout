# System Architecture Overview

This document describes the current implemented architecture (Phases 1–3) and the remaining planned Phase 4 components for the **Talent Market Scout Agent**.

---

## 1. Current Implemented Architecture (Phases 1–3)
- **CLI Runner (`main.py`):** Accepts a hiring request, manages a `thread_id`, handles LangGraph `__interrupt__` payloads, resumes via `Command(resume=...)`, and reports the search plan and retrieval summary.
- **Configuration (`app/config.py`):** Centralized `Settings` dataclass backed by `python-dotenv`, with deferred validation (`validate_gemini()`, `validate_adzuna()`) and `repr=False` secret protection.
- **Typed State & Schemas (`app/state.py`, `app/schemas.py`):** `ScoutState` (`TypedDict` with `add_messages` reducer), `SearchPlan`, `JobPosting`, and `JobSearchResult`.
- **LangGraph Orchestration (`app/graph.py`, `app/nodes.py`):** Explicit `StateGraph` compiled with `MemorySaver`, featuring:
  - `intake_node` → `route_after_intake`
  - `clarification_node` (`interrupt()`) → `apply_clarification_node` (`Command(resume=...)`)
  - `search_planning_node` → `search_agent_node` (Gemini `bind_tools([adzuna_job_search])`)
  - `tool_node` (`ToolNode([adzuna_job_search])`) → `collect_jobs_node`
  - `route_after_collect` → `broaden_search_node` (up to 2 additional attempts, max 3 total) or `completion_node`
- **External Data Tooling (`app/tools.py`):** `@tool adzuna_job_search` wrapping `search_jobs()`, normalization, two-tier deduplication, and explicit `AdzunaAPIError` handling.

## 2. End-to-End Workflow Diagram

```text
User Input (main.py / start_scout_session)
   │
   ▼
[intake_node] ──(unclear?)──► [clarification_node: interrupt()] ──(Command(resume=...))──► [apply_clarification_node]
   │                                                                                                  │
   └───────────────────────────────(clear)────────────────────────────────────────────────────────────┤
                                                                                                      ▼
                                                                                            [search_planning_node]
                                                                                                      │
                                                                                                      ▼
                                                                                            [search_agent_node (Gemini + bind_tools)]
                                                                                                      │
                                                                                                      ▼
                                                                                            [tool_node (adzuna_job_search)]
                                                                                                      │
                                                                                                      ▼
                                                                                            [collect_jobs_node (deduplicate)]
                                                                                                      │
                                        ┌──(insufficient & attempts < 3)── [broaden_search_node] ◄────┤
                                        │                                                             │ (enough or attempts == 3)
                                        └─────────────────────────────────────────────────────────────▼
                                                                                            [completion_node]
                                                                                                      │
                                                                                                      ▼
                                                                                            [analyze_market_node] (Phase 4)
                                                                                                      │
                                                                                                      ▼
                                                                                            [generate_report_node] (Phase 4)
```

## 3. Market Analysis & Report Generation (Implemented — Phase 4)
- **Market Analysis Node (`app/nodes.py`, `app/analysis.py`):** Deterministic demand, recency, and compensation statistics (`Q1`, `median`, `Q3`), plus batched Gemini structured skill extraction (`batch_size=200`) with synonym normalization.
- **Report Generation & Export (`app/nodes.py`, `app/export.py`):** Evidence-based `HiringOutlook` and `ConfidenceLevel` tagging, grounded `MarketRecommendations`, Pydantic-validated `TalentMarketBrief`, and non-overwriting JSON/Markdown export.
