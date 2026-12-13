"""Reusable JSON and Markdown export utilities for TalentMarketBrief."""

from datetime import datetime, timezone
from pathlib import Path

from app.schemas import TalentMarketBrief


def render_report_markdown(brief: TalentMarketBrief) -> str:
    """Render a validated ``TalentMarketBrief`` as readable Markdown."""
    comp = brief.compensation
    demand = brief.demand
    rec = brief.recommendations
    notes = brief.run_notes

    lines: list[str] = [
        f"# Talent Market Brief: {brief.role}",
        "",
        f"- **Location:** {brief.location or 'India (all locations)'}",
        f"- **Generated At:** {brief.generated_at.isoformat()}",
        f"- **Hiring Outlook:** **{brief.hiring_outlook.category}** — {brief.hiring_outlook.reason}",
        "",
        "## Executive Summary",
        brief.summary,
        "",
        "## Demand & Volume",
        f"- **Unique Postings Analysed:** {demand.total_postings}",
        f"- **Recent Postings (Last {demand.recency_window_days} Days):** {demand.recent_postings_count}",
        f"- **Missing Creation Dates:** {demand.missing_dates_count}",
        f"- **Recency Summary:** {demand.posting_recency_summary}",
        f"- **Coverage Note:** {demand.source_coverage_note}",
        "",
        "### Top Hiring Employers",
    ]

    if demand.top_employers:
        for emp in demand.top_employers:
            lines.append(f"- {emp.employer}: {emp.posting_count} posting(s)")
    else:
        lines.append("- No employer names disclosed in retrieved postings.")

    lines.extend(["", "## Compensation Analysis"])
    if comp.comparable_salary_sample_size > 0:
        lines.extend(
            [
                f"- **Currency / Period:** {comp.currency} ({comp.salary_period})",
                f"- **Observed Range:** {comp.salary_min:,.2f} – {comp.salary_max:,.2f}",
                f"- **Median Salary:** {comp.median_salary:,.2f}",
                f"- **Interquartile Range (Q1–Q3):** {comp.lower_quartile:,.2f} – {comp.upper_quartile:,.2f}",
            ]
        )
    else:
        lines.append("- **Comparable Salary Statistics:** Unavailable (insufficient compatible salary records).")

    lines.extend(
        [
            f"- **Salary Disclosure:** {comp.salary_disclosure_count} posting(s) ({comp.salary_disclosure_percentage}%)",
            f"- **Comparable Sample Size:** {comp.comparable_salary_sample_size}",
            f"- **Excluded Salary Records:** {comp.excluded_salary_count}",
        ]
    )
    if comp.compensation_limitations:
        lines.append("- **Limitations:** " + " ".join(comp.compensation_limitations))

    lines.extend(["", "## Top Requested Skills"])
    if brief.skills:
        lines.extend(
            [
                "| Skill | Postings | Share (%) | Confidence |",
                "| --- | ---: | ---: | --- |",
            ]
        )
        for skill in brief.skills:
            lines.append(
                f"| {skill.skill_name} | {skill.posting_count} | {skill.percentage}% | {skill.confidence} |"
            )
    else:
        lines.append("- No skills extracted from available job descriptions.")

    lines.extend(["", "## Key Market Insights"])
    for insight in brief.insights:
        lines.append(
            f"- **[{insight.confidence}] {insight.category}:** {insight.finding} "
            f"(Evidence: {insight.evidence_count} posting(s)) — {insight.explanation}"
        )

    lines.extend(
        [
            "",
            "## Recommendations",
            f"- **Suggested Job Title:** {rec.suggested_job_title}",
        ]
    )
    if rec.recommended_salary_min is not None and rec.recommended_salary_max is not None:
        lines.append(
            f"- **Recommended Salary Band:** {rec.currency} {rec.recommended_salary_min:,.2f} – "
            f"{rec.recommended_salary_max:,.2f} ({rec.salary_period})"
        )
    else:
        lines.append("- **Recommended Salary Band:** Unavailable (insufficient comparable data)")

    lines.extend(
        [
            f"- **Top Skills to Highlight:** {', '.join(rec.top_skills) if rec.top_skills else 'None'}",
            f"- **Reasoning:** {rec.recommendations_reasoning}",
            "",
            "## Run Notes",
            f"- **Original Request:** {notes.original_request}",
            f"- **Postings Analysed:** {notes.postings_analysed}",
            f"- **Search Attempts:** {notes.search_attempts}",
            f"- **Questions Asked:** {len(notes.questions_asked)}",
            f"- **Answers Received:** {notes.answers_received or 'None'}",
            f"- **Data Sources:** {', '.join(notes.data_sources) if notes.data_sources else 'None'}",
        ]
    )
    if notes.assumptions:
        lines.append("- **Assumptions:** " + "; ".join(notes.assumptions))
    if notes.limitations:
        lines.append("- **Limitations:** " + "; ".join(notes.limitations))

    return "\n".join(lines) + "\n"


def _resolve_non_overwriting_paths(
    directory: Path,
    base_name: str,
) -> tuple[Path, Path]:
    """Return ``(json_path, md_path)`` without overwriting existing files."""
    json_path = directory / f"{base_name}.json"
    md_path = directory / f"{base_name}.md"
    if not json_path.exists() and not md_path.exists():
        return json_path, md_path

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    candidate_json = directory / f"{base_name}-{stamp}.json"
    candidate_md = directory / f"{base_name}-{stamp}.md"
    counter = 1
    while candidate_json.exists() or candidate_md.exists():
        candidate_json = directory / f"{base_name}-{stamp}-{counter}.json"
        candidate_md = directory / f"{base_name}-{stamp}-{counter}.md"
        counter += 1
    return candidate_json, candidate_md


def export_report_files(
    brief: TalentMarketBrief,
    output_dir: Path | str = "samples",
    *,
    base_name: str = "sample-report",
    overwrite: bool = False,
) -> tuple[Path, Path]:
    """Serialize ``TalentMarketBrief`` to matching JSON and Markdown files."""
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)

    if overwrite:
        json_path = directory / f"{base_name}.json"
        md_path = directory / f"{base_name}.md"
    else:
        json_path, md_path = _resolve_non_overwriting_paths(directory, base_name)

    json_content = brief.model_dump_json(indent=2) + "\n"
    md_content = render_report_markdown(brief)

    json_path.write_text(json_content, encoding="utf-8")
    md_path.write_text(md_content, encoding="utf-8")
    return json_path, md_path
