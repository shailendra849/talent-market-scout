# Talent Market Scout Agent — Technical Specification

## 1. Problem Statement
Recruiting and staffing teams need an automated, trustworthy way to evaluate hiring market conditions (demand volume, compensation ranges, and in-demand skills) for a target role and location using live job-market data rather than static LLM memory.

## 2. Project Objectives
1. Accept structured or natural-language hiring requirements (role, location, seniority, employment type, preferences).
2. Clarify ambiguous requirements interactively before executing market searches.
3. Retrieve real job postings from the Adzuna Jobs API (India endpoint) with bounded pagination and robust error handling.
4. Normalize and deduplicate retrieved job postings into typed Pydantic models.
5. Analyze job demand, compensation, and required skills strictly from retrieved postings.
6. Generate an evidence-backed, structured talent market brief.

## 3. Required Technologies
- **Language:** Python 3.11+ (project validated on Python 3.12.7)
- **Orchestration:** LangGraph, LangChain
- **LLM Integration:** `langchain-google-genai` (Gemini API, default `gemini-2.5-flash`)
- **Validation & Schemas:** Pydantic v2
- **HTTP & Config:** `requests`, `python-dotenv`
- **Testing:** `pytest`

## 4. Functional Requirements
- **FR-1 (Configuration):** Centralized environment loading via `app/config.py` using `python-dotenv`, with deferred service-level validation.
- **FR-2 (Clarification):** Detect missing/ambiguous hiring parameters and ask clarifying questions via human-in-the-loop before searching.
- **FR-3 (Live Job Retrieval):** Query Adzuna Jobs API (`GET https://api.adzuna.com/v1/api/jobs/in/search/{page}`) with bounded pagination, optional salary filters, and optional freshness filters.
- **FR-4 (Normalization & Deduplication):** Normalize heterogeneous Adzuna fields into `JobPosting` models and remove duplicates by `job_id` or normalized `(title, company, location)` fingerprint.
- **FR-5 (Bounded Search Refinement):** Perform at most **two additional search attempts** when initial results yield insufficient postings (e.g., broadening location or query terms).
- **FR-6 (Market & Salary Analysis):** Compute demand, salary, and skill insights strictly from retrieved postings without fabricating missing values.
- **FR-7 (Structured Output):** Produce a Pydantic-validated talent market report.

## 5. Non-Functional Requirements
- **NFR-1 (Security):** No hardcoded API keys; `.env` excluded via `.gitignore`; secrets excluded from logs, `repr()`, and exceptions.
- **NFR-2 (Reliability):** Explicit handling of HTTP `401`/`403`, `429`, `5xx`, timeouts, connection errors, and malformed JSON.
- **NFR-3 (Testability):** Comprehensive `pytest` coverage using mocked HTTP responses and synthetic fixtures without requiring live API keys.
- **NFR-4 (Modularity):** Clean separation of concerns across `config.py`, `schemas.py`, `tools.py`, `state.py`, `nodes.py`, `prompts.py`, and `graph.py`.

## 6. Agent Workflow (Target Architecture)
1. **Parse Requirements:** Extract role, location, seniority, and constraints from user input.
2. **Clarify (Conditional):** If requirements are ambiguous, invoke `interrupt()` and resume with `Command(resume=...)`.
3. **Search Jobs:** Invoke the Adzuna search `@tool` to fetch and normalize postings.
4. **Evaluate Sufficiency (Conditional):** If postings are insufficient and retry count `< 2`, refine query and re-search (at most two additional attempts).
5. **Analyze & Synthesize:** Analyze demand, compensation, and skills from retrieved postings.
6. **Generate Report:** Emit a Pydantic structured market brief.

## 7. API Integration Requirements
- **Provider:** Adzuna Jobs API (India: `in`)
- **Endpoint:** `GET https://api.adzuna.com/v1/api/jobs/in/search/{page}`
- **Parameters:** `app_id`, `app_key`, `results_per_page`, `what`, `where`, optional `salary_min`, `salary_max`, optional freshness (`max_days_old`).
- **Constraints:** No web scraping; bounded requests; configurable timeout; safe logging.

## 8. LangGraph Requirements (Implemented — Phase 3)
- `StateGraph` orchestration in `app/graph.py` with explicit nodes and conditional edges.
- Typed graph state (`ScoutState` `TypedDict` with `add_messages` reducer in `app/state.py`).
- `interrupt()` and `Command(resume=...)` for human-in-the-loop clarification (`clarification_node` / `apply_clarification_node`).
- `MemorySaver` checkpointer keyed by stable `thread_id`.
- Conditional routing for clarification (`route_after_intake`) and bounded search retries (`route_after_collect`, max 2 additional attempts / 3 total).
- LangChain `@tool` (`adzuna_job_search`) bound via `bind_tools()` and executed through `ToolNode`.

## 9. Pydantic Output Requirements (Implemented — Phase 4)
- Normalized `JobPosting` and `JobSearchResult` models (`app/schemas.py`).
- Structured market analysis and final report models (`MarketDemandAnalysis`, `CompensationAnalysis`, `SkillInsight`, `MarketInsight`, `MarketRecommendations`, `HiringOutlook`, `RunNotes`, and `TalentMarketBrief`) validated via Pydantic v2.

## 10. Deliverables
- Modular Python codebase under `app/`.
- Entry point `main.py`.
- Comprehensive unit/integration test suite under `tests/`.
- Sample outputs under `samples/`.
- Permanent project & phase documentation under `docs/` and `README.md`.

## 11. Edge Cases
- Missing or blank API credentials (`GOOGLE_API_KEY`, `ADZUNA_APP_ID`, `ADZUNA_APP_KEY`).
- Empty search results (`count == 0`, `results == []`).
- Partial/missing fields in Adzuna records (missing `company.display_name`, missing `salary_min`/`salary_max`, missing `description`, inconsistent `location.display_name`).
- Duplicate postings across pages or with missing `id`.
- HTTP `401`/`403` auth failures, `429` rate limits, `5xx` server errors, timeouts, connection errors, and invalid JSON.

## 12. Evaluation Criteria
- Clean, modular, type-annotated Python architecture.
- Real Adzuna API integration with proper normalization, deduplication, and error handling.
- Correct LangGraph `StateGraph` with HITL (`interrupt` / `Command(resume=...)`), checkpointer, and bounded search retries.
- Evidence-based analysis with zero fabricated market data.
- Passing `pytest` suite and accurate documentation.
