# Talent Market Scout Agent

An evidence-backed AI agent built with **LangGraph**, **LangChain**, **Gemini**, and the **Adzuna Jobs API** for the Joveo AI Enablement Engineer Fellowship technical assessment.

## Overview

The **Talent Market Scout Agent** helps hiring teams, staffing firms, and customer success managers evaluate role feasibility, live demand, compensation bands, and in-demand skills using real job postings rather than static LLM memory.

## Problem Statement

Manual job-board research is slow and inconsistent, while ungrounded LLM answers fabricate salary bands and market counts. This agent combines structured LangGraph orchestration, human-in-the-loop clarification, live Adzuna job retrieval, and deterministic Python analytics to produce auditable talent market briefs.

## Key Capabilities

- **Intake & Ambiguity Detection:** Identifies missing or generic roles (`"Engineer"`, `"Developer"`) and overly broad locations (`"Texas"`) before searching.
- **Human-in-the-Loop (`interrupt()` / `Command(resume=...)`):** Pauses execution with 1–3 targeted questions, persists state in `MemorySaver` keyed by `thread_id`, and resumes from the exact checkpoint.
- **Adzuna Jobs API Tool Calling (`@tool` + `ToolNode`):** Gemini calls `adzuna_job_search` (`bind_tools`) with bounded pagination and typed error handling.
- **Bounded Search Broadening:** Automatically broadens queries up to **2 additional attempts** (3 total) when unique postings fall below `target_postings`.
- **Deterministic Market Analysis:** Computes unique demand, runtime recency, normalized top employers, posting-level salary midpoints, and inclusive linear quartiles (`Q1`, `median`, `Q3`) in Python.
- **Batched Skill Extraction:** Splits `>200` postings into batches of `200`, extracts skills via Gemini structured output, normalizes synonyms (`SKILL_SYNONYMS`), and counts each skill at most once per posting.
- **FastAPI Backend (`app/api/`, `app/api_main.py`):** Exposes `/api/health`, `/api/sessions`, `/api/sessions/{thread_id}/resume`, and `/api/sessions/{thread_id}/download/{json|markdown}` over the existing `compiled_graph` and `MemorySaver`.
- **React + TypeScript Frontend (`frontend/`):** B2B web interface for submitting hiring requests, answering multi-question `interrupt()` clarifications, viewing market insights, and downloading JSON/Markdown reports.
- **Pydantic-Validated JSON & Markdown Export:** Validates `TalentMarketBrief` and exports matching `.json` and `.md` reports without overwriting existing files.

## Architecture Overview

```text
User Input (main.py)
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
                                                                                            [analyze_market_node]
                                                                                                      │
                                                                                                      ▼
                                                                                            [generate_report_node]
```

## Technology Stack

- **Python 3.11+** (validated on Python 3.12.7)
- **LangGraph** (`StateGraph`, `MemorySaver`, `interrupt`, `Command`, `ToolNode`)
- **LangChain & `langchain-google-genai`** (Gemini API)
- **Pydantic v2**
- **Requests & `python-dotenv`**
- **Pytest**

## LangGraph Workflow & Human-in-the-Loop

1. `intake_node` parses role, location, seniority, employment type, and work mode.
2. When ambiguous, `clarification_node` calls `interrupt()` to expose 1–3 questions and pauses at the `MemorySaver` checkpoint.
3. The caller resumes with `Command(resume=answers)` using the **same `thread_id`**, updating state via `apply_clarification_node`.
4. `search_planning_node` builds a `SearchPlan`, and `search_agent_node` invokes Gemini with `bind_tools([adzuna_job_search])`.
5. `collect_jobs_node` deduplicates by source `job_id` or normalized `(title, company, location)` fingerprint, routing to `broaden_search_node` (max 2 retries) or `completion_node`.
6. `analyze_market_node` and `generate_report_node` compute metrics, extract skills, and validate `TalentMarketBrief`.

## Adzuna Integration

- **Endpoint:** `GET https://api.adzuna.com/v1/api/jobs/in/search/{page}`
- **Bounds:** `results_per_page` (`1..50`), `max_pages` (`1..5`), configurable timeout (`15s` default).
- **Error Handling:** Typed exceptions (`AdzunaAuthError`, `AdzunaRateLimitError`, `AdzunaServerError`, `AdzunaTimeoutError`, `AdzunaConnectionError`, `AdzunaResponseError`, `AdzunaValidationError`).

## Market Analysis Methodology

- **Demand:** Counts unique postings, evaluates recency (`7` days default from runtime UTC), tracks missing `created_at` dates, and normalizes employer names.
- **Compensation:** Assumes Adzuna India salaries are `INR` `annual` unless posting text shows incompatible periods (`hourly`, `monthly`, `weekly`, `daily`) or foreign currencies (`USD`, `EUR`, `GBP`), which are excluded and reported. Uses inclusive linear interpolation for `Q1`, `median`, and `Q3`.
- **Confidence & Outlook:** Project-defined `ConfidenceConfig` (`High`, `Medium`, `Low`) and deterministic `HiringOutlook` (`Favourable`, `Competitive`, `Hard to fill`).

## Project Structure

```text
talent-market-scout/
├── app/
│   ├── __init__.py
│   ├── analysis.py
│   ├── config.py
│   ├── export.py
│   ├── graph.py
│   ├── nodes.py
│   ├── prompts.py
│   ├── schemas.py
│   ├── state.py
│   └── tools.py
├── docs/
│   ├── agent.md
│   ├── skill.md
│   ├── project-specs.md
│   ├── phase-wise.md
│   ├── architecture/system-overview.md
│   └── submission/
│       └── technical-writeup.md
├── samples/
│   ├── clear-request/
│   ├── ambiguous-request/
│   ├── sample-report.json
│   └── sample-report.md
├── tests/
│   ├── test_config.py
│   ├── test_adzuna_tools.py
│   ├── test_phase3_agent.py
│   ├── test_phase4_analysis.py
│   └── test_phase5_edge_cases.py
├── .env.example
├── .gitignore
├── main.py
├── README.md
└── requirements.txt
```

## Installation & Setup

```bash
git clone <repository-url>
cd talent-market-scout

python -m venv .venv
```

Windows:

```powershell
.venv\Scripts\activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

## Environment Configuration

Configure `.env` using `.env.example`:

```env
GOOGLE_API_KEY=
ADZUNA_APP_ID=
ADZUNA_APP_KEY=
GOOGLE_MODEL=gemini-2.5-flash
```

## How to Run (Web Application — Two Terminals on Windows PowerShell)

Terminal 1 — FastAPI Backend:

```powershell
.venv\Scripts\activate
python -m uvicorn app.api_main:app --reload
```

Terminal 2 — React Frontend (Vite):

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` in your browser. Submit a hiring request, answer any `interrupt()` clarification questions if prompted (resuming the same `thread_id`), inspect the Market Brief dashboard, and download the generated JSON or Markdown report.

## How to Run (CLI)

```bash
python main.py
```

Or pass a request directly:

```bash
python main.py --request "Data Analyst, Bangalore" --target-postings 15
```

## How to Execute Tests

Backend & Agent (Python):

```bash
python -m pytest -v
```

Frontend (Vitest + React Testing Library):

```bash
cd frontend
npm test
```

## Sample Runs

Two live end-to-end sample runs (executed against Adzuna India + Gemini) are documented in `samples/`:

- **Clear Request (`"Data Analyst, Bangalore"`):** [samples/clear-request/final-report.md](file:///d:/Downloads/talent-market-scout/samples/clear-request/final-report.md) & [final-report.json](file:///d:/Downloads/talent-market-scout/samples/clear-request/final-report.json) — 0 interruptions, 1 search attempt, 20 unique postings analysed, median `INR 825,000.00`, outlook `Favourable`.
- **Ambiguous Request (`"Engineer, Texas"`):** [samples/ambiguous-request/final-report.md](file:///d:/Downloads/talent-market-scout/samples/ambiguous-request/final-report.md) & [final-report.json](file:///d:/Downloads/talent-market-scout/samples/ambiguous-request/final-report.json) — paused via `interrupt()` with 3 questions, resumed via `Command(resume=...)` on the same `thread_id`, broadened across 3 attempts to 20 unique postings, outlook `Competitive`.

## Example Output

```text
=== Talent Market Scout Agent ===
Welcome to Talent Market Scout Agent.
Status: LangGraph workflow and Adzuna tool initialized.
Configured model: gemini-2.5-flash
```

## Known Limitations

- The Adzuna client targets the India endpoint (`/v1/api/jobs/in/search/{page}`); non-India locations trigger bounded broadening to India-wide results on attempt 3.
- Bounded API samples do not represent the entire labour market.
- When `broaden_search_node` clears `search_location` on attempt 3, `generate_report_node` falls back to the original `location` label in the report header.

## Security Considerations

- API keys are loaded exclusively from `.env` via `python-dotenv` and excluded from `Settings.__repr__()`, logs, and exception messages.
- `.env` is ignored by `.gitignore`, while `.env.example` remains safe to commit.
- Job descriptions are treated as untrusted external text in LLM prompts.
