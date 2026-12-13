# Talent Market Scout Agent — Identity & Operational Principles

## Project Name
**Talent Market Scout Agent** (Joveo AI Enablement Engineer Fellowship Technical Assessment)

## Purpose and Business Problem
Hiring teams, staffing firms, and customer success managers frequently need rapid, data-backed answers to market feasibility questions before launching or recalibrating a recruiting campaign:
- Is there sufficient active talent demand for a given role in a target geography?
- What compensation ranges are employers currently advertising?
- Which technical skills, qualifications, and contract types dominate live postings?

Manual job-board research is slow, inconsistent, and prone to anecdotal bias. The **Talent Market Scout Agent** automates live job-market intelligence gathering and synthesizes structured, evidence-backed talent market briefs from real job postings.

## Target Users
- **Hiring Teams & Talent Acquisition Leads** — scoping new requisitions, calibrating compensation bands, and validating role feasibility.
- **Staffing & Recruiting Firms** — benchmarking client requirements against live market supply/demand.
- **Customer Success Managers (CSMs)** — advising recruitment-marketing clients on realistic job titles, budgets, and campaign expectations.

## Expected Inputs
The agent accepts hiring requirements such as:
- **Role / Job Title** (e.g., `"Senior Python Backend Engineer"`)
- **Location** (e.g., `"Bengaluru"`, `"Hyderabad"`, `"Remote"` / India market)
- **Seniority Level** (e.g., Junior, Mid-level, Senior, Lead)
- **Employment / Contract Type** (e.g., Full-time, Part-time, Contract, Permanent)
- **Optional Preferences** (e.g., salary expectations, recency/freshness window, domain/industry focus)

## Expected Outputs
An **evidence-backed talent market brief** containing:
- Normalized job posting dataset retrieved from the Adzuna Jobs API (with source identifiers and redirect URLs).
- Demand overview (total postings retrieved, bounded search scope, top hiring companies/locations).
- Compensation summary derived strictly from observed postings (never fabricated).
- Extracted core skills and qualification signals.
- Actionable hiring recommendations grounded in retrieved evidence.

## Agent Behaviour & Operational Principles
1. **Evidence-Based Reporting:** Every statistic, salary range, employer mention, and skill insight must trace back to retrieved Adzuna job postings. Missing fields (e.g., undisclosed salaries or company names) must be reported as unavailable rather than invented.
2. **Bounded & Transparent Scope:** Searches use bounded pagination and explicit API limits. The agent must never claim to cover the entire job market when only a bounded sample of postings was retrieved.
3. **Reliability & Fail-Loudly Semantics:** API failures, rate limits (`429`), authentication errors (`401`/`403`), timeouts, and malformed responses must surface clear, safe diagnostics rather than silently returning empty results.
4. **Secret Protection:** API credentials (`GOOGLE_API_KEY`, `ADZUNA_APP_ID`, `ADZUNA_APP_KEY`) are loaded from environment variables via `app/config.py` and never hardcoded or exposed in logs, exceptions, or outputs.

## Human-in-the-Loop Workflow (Implemented — Phase 3)
When hiring requirements are ambiguous or underspecified (e.g., generic role like `"Engineer"`/`"Developer"` or missing/broad location like `"Texas"`), the `StateGraph` (`app/graph.py`) pauses execution in `clarification_node` via `interrupt()` to ask 1–3 targeted questions, persists the checkpoint in `MemorySaver` under a stable `thread_id`, and resumes cleanly via `Command(resume=...)` into `apply_clarification_node`, `search_planning_node`, and the Gemini tool-calling loop (`adzuna_job_search` + `ToolNode`) with at most two additional broadened search attempts.

## Market Analysis & Reporting (Implemented — Phase 4)
After retrieval completes, `analyze_market_node` and `generate_report_node` compute deterministic demand and compensation statistics (`app/analysis.py`), run batched Gemini structured skill extraction (splitting >200 postings into batches of 200), assign evidence-based confidence tags (`High`, `Medium`, `Low`) and a `HiringOutlook` (`Favourable`, `Competitive`, `Hard to fill`), and emit a Pydantic-validated `TalentMarketBrief` in both JSON and Markdown (`app/export.py`).
When hiring requirements are ambiguous or underspecified (e.g., generic role like `"Engineer"`/`"Developer"` or missing/broad location like `"Texas"`), the `StateGraph` (`app/graph.py`) pauses execution in `clarification_node` via `interrupt()` to ask 1–3 targeted questions, persists the checkpoint in `MemorySaver` under a stable `thread_id`, and resumes cleanly via `Command(resume=...)` into `apply_clarification_node`, `search_planning_node`, and the Gemini tool-calling loop (`adzuna_job_search` + `ToolNode`) with at most two additional broadened search attempts.
