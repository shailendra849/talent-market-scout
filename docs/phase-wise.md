# Talent Market Scout Agent — Phase-Wise Implementation Roadmap

---

## Phase 1: Project Foundation and Setup
- **Status:** COMPLETED
- **Objective:** Establish a clean, modular Python 3.11+ project structure, dependency configuration, centralized environment/config handling, and verified startup entry point.
- **Main Implementation Tasks:**
  - Create `app/` package modules (`__init__.py`, `config.py`, `graph.py`, `state.py`, `nodes.py`, `tools.py`, `schemas.py`, `prompts.py`), `tests/`, and `samples/`.
  - Configure `requirements.txt`, `.env.example`, `.env`, and `.gitignore`.
  - Implement `app/config.py` with `python-dotenv` and deferred service validation.
  - Implement `main.py` startup banner and `tests/test_config.py`.
- **Expected Files:** `app/*`, `tests/__init__.py`, `tests/test_config.py`, `main.py`, `requirements.txt`, `.env.example`, `.env`, `.gitignore`, `README.md`.
- **Dependencies on Previous Phases:** None.
- **Completion Criteria:** `.venv` created, dependencies installed, `main.py` runs cleanly without API keys, imports succeed, `pytest` passes, `.env` protected by `.gitignore`.

---

## Phase 2: Adzuna Jobs API Integration + Project Documentation
- **Status:** COMPLETED
- **Objective:** Integrate the official Adzuna Jobs API (India endpoint) with normalized Pydantic schemas, deduplication, bounded pagination, comprehensive error handling, mocked `pytest` tests, and permanent project documentation under `docs/`.
- **Main Implementation Tasks:**
  - Create permanent documentation in `docs/` (`agent.md`, `skill.md`, `project-specs.md`, `phase-wise.md`, `phases/phase-01-*`, `architecture/system-overview.md`).
  - Define `JobPosting` and search result schemas in `app/schemas.py`.
  - Implement Adzuna client, normalization, deduplication, and bounded search interface in `app/tools.py`.
  - Add mocked `pytest` suite covering normalization, deduplication, edge cases, and error handling.
  - Document Phase 2 completion and update `README.md`.
- **Expected Files:** `app/schemas.py`, `app/tools.py`, `tests/test_adzuna_tools.py`, `docs/**`, `README.md`.
- **Dependencies on Previous Phases:** Phase 1 (`app/config.py`, `.venv`, `pytest`).
- **Completion Criteria:** All unit tests pass with mocked HTTP responses, imports and `main.py` succeed, JSON summaries validate, `.env` security verified, no Phase 3 features prematurely implemented.

---

## Phase 3: LangGraph Agent Architecture and Human-in-the-Loop
- **Status:** COMPLETED
- **Objective:** Implement the LangGraph `StateGraph` workflow with typed state, conditional routing, LangChain `@tool` wrapping for Adzuna search, `MemorySaver` checkpointing, and `interrupt()` / `Command(resume=...)` human-in-the-loop clarification.
- **Main Implementation Tasks:**
  - Define typed graph state in `app/state.py`.
  - Wrap Adzuna search service as a LangChain `@tool` in `app/tools.py`.
  - Implement requirement parsing, clarification (`interrupt()`), search, and bounded retry (max 2 additional search attempts) nodes in `app/nodes.py` and `app/prompts.py`.
  - Assemble and compile `StateGraph` with `MemorySaver` in `app/graph.py`.
  - Update `main.py` and add LangGraph workflow tests.
- **Expected Files:** `app/state.py`, `app/nodes.py`, `app/prompts.py`, `app/graph.py`, `app/tools.py`, `main.py`, `tests/test_graph.py`, `docs/phases/phase-03-*`.
- **Dependencies on Previous Phases:** Phase 1 (`app/config.py`), Phase 2 (`app/schemas.py`, `app/tools.py`).
- **Completion Criteria:** Graph compiles and executes end-to-end with mocked LLM/API calls, HITL pause/resume works via `interrupt()` and `Command(resume=...)`, retry cap (`<= 2` additional searches) enforced.

---

## Phase 4: AI Market Analysis and Structured Report Generation
- **Status:** COMPLETED
- **Objective:** Implement evidence-backed hiring market analysis, descriptive salary statistics, LLM-assisted skill extraction, and Pydantic structured report generation.
- **Main Implementation Tasks:**
  - Add market brief and analysis Pydantic schemas in `app/schemas.py`.
  - Implement deterministic demand & salary aggregation helpers and Gemini-backed skill/synthesis nodes in `app/nodes.py` and `app/prompts.py`.
  - Integrate analysis and structured output into `app/graph.py`.
  - Add tests verifying zero fabricated data and accurate structured output.
- **Expected Files:** `app/schemas.py`, `app/nodes.py`, `app/prompts.py`, `app/graph.py`, `tests/test_analysis.py`, `docs/phases/phase-04-*`.
- **Dependencies on Previous Phases:** Phase 2 (normalized postings), Phase 3 (LangGraph workflow).
- **Completion Criteria:** Structured market reports validate against Pydantic schemas, salary/demand metrics match retrieved postings, and all tests pass.

---

## Phase 5: Testing, Documentation, Samples and Submission
- **Status:** COMPLETED

---

## Phase 6: React Web Application & FastAPI Backend
- **Status:** COMPLETED
- **Objective:** Expose the existing LangGraph agent via FastAPI and build a clean React + TypeScript + Vite web interface supporting hiring requests, multi-question HITL clarification (`interrupt()` / `Command(resume=...)`), market insights visualization, and JSON/Markdown report downloads.
- **Expected Files:** `app/api/*`, `app/api_main.py`, `frontend/**`, `tests/test_phase6_api.py`, `docs/phases/phase-06-*`, `README.md`.
- **Dependencies on Previous Phases:** Phases 1–5 (`compiled_graph`, `MemorySaver`, `TalentMarketBrief`, `app/config.py`).
- **Completion Criteria:** FastAPI and Vite servers start cleanly, backend & frontend tests pass, live HITL resume verified, CLI preserved.
- **Objective:** Finalize end-to-end verification, generate sample market briefs under `samples/`, polish documentation, and prepare the repository for assessment submission.
- **Main Implementation Tasks:**
  - Run full regression test suite and static/quality checks.
  - Generate and store verified sample outputs in `samples/`.
  - Finalize `README.md`, `docs/phase-wise.md`, and `docs/phases/phase-05-*`.
  - Perform final security audit (no secrets committed).
- **Expected Files:** `samples/*`, `README.md`, `docs/phases/phase-05-*`.
- **Dependencies on Previous Phases:** Phases 1–4.
- **Completion Criteria:** Full test suite passes, sample artifacts saved, documentation 100% aligned with code, repository submission-ready.
