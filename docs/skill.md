# Agent Skills & Capabilities

This document tracks technical capabilities of the **Talent Market Scout Agent**, clearly distinguishing **Implemented** capabilities from **Planned** capabilities.

---

## 1. Job Search and Retrieval
- **Status:** Implemented (Phase 2)
- **Scope:** Query the official Adzuna Jobs API (`GET https://api.adzuna.com/v1/api/jobs/in/search/{page}`) using `requests` with configurable timeouts, bounded pagination, and support for `what`, `where`, `results_per_page`, `salary_min`, `salary_max`, and date freshness (`max_days_old`).

## 2. Job Data Normalization
- **Status:** Implemented (Phase 2)
- **Scope:** Map raw Adzuna JSON records into validated Pydantic `JobPosting` models (`app/schemas.py`), normalizing missing company names, missing/numeric salaries, descriptions, locations, redirect URLs, and timestamps without fabricating missing values.

## 3. Duplicate Detection
- **Status:** Implemented (Phase 2)
- **Scope:** Deduplicate retrieved postings in `app/tools.py` using a two-tier strategy:
  1. Primary key: source `job_id` when present.
  2. Fallback key: normalized fingerprint of `(title, company, location)` when `job_id` is unavailable.

## 4. Error Handling and Recovery
- **Status:** Implemented (Phase 2)
- **Scope:** Explicit exception hierarchy for missing credentials, invalid request parameters, HTTP `401`/`403`, HTTP `429` rate limits, HTTP `5xx` server errors, connection failures, timeouts, invalid JSON, and unexpected response structures. Never converts API errors into silent empty results.

## 5. Hiring Market Analysis
- **Status:** Implemented (Phase 4)
- **Scope:** Deterministic demand volume, runtime recency distribution (`created_at` with missing-date tracking), normalized top employers, title variations, and bounded-sample caveats in `app/analysis.py`.

## 6. Salary Analysis
- **Status:** Implemented (Phase 4)
- **Scope:** Deterministic compensation statistics (`salary_min`, `salary_max`, `median_salary`, `Q1`, `Q3` via inclusive linear interpolation), posting-level midpoints, disclosure percentage, and exclusion of incompatible/unknown salary periods or currencies.

## 7. Skill Extraction
- **Status:** Implemented (Phase 4)
- **Scope:** Batched Gemini structured skill extraction (`BatchSkillExtractionResult`, batch size `200`), synonym normalization (`SKILL_SYNONYMS`), once-per-posting counting, and Python frequency/percentage calculation.

## 8. Structured Reporting
- **Status:** Implemented (Phase 4)
- **Scope:** Pydantic-validated `TalentMarketBrief` (`app/schemas.py`), evidence-based confidence tags (`High`/`Medium`/`Low`), deterministic `HiringOutlook`, grounded `MarketRecommendations`, and non-overwriting JSON/Markdown export (`app/export.py`).

## 9. LangGraph Orchestration
- **Status:** Implemented (Phase 3)
- **Scope:** `StateGraph` (`app/graph.py`) with typed `ScoutState` (`app/state.py`), conditional routing (`route_after_intake`, `route_after_search_agent`, `route_after_collect`), `adzuna_job_search` `@tool` bound via `bind_tools()`, `ToolNode` execution, and bounded retry/broadening capped at 2 additional search attempts (3 total).

## 10. Human-in-the-Loop
- **Status:** Implemented (Phase 3)
- **Scope:** Pauses the `StateGraph` via `interrupt()` in `clarification_node` when role or location is missing/ambiguous, persists state with `MemorySaver` keyed by `thread_id`, and resumes via `Command(resume=...)` into `apply_clarification_node`.
