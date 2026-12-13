"""Application entry point and CLI runner for Talent Market Scout Agent."""

import argparse
import sys
from typing import Any
import uuid

from app.config import Settings, get_settings
from app.graph import resume_scout_session, start_scout_session


def build_welcome_banner(settings: Settings) -> str:
    """Format the startup banner without exposing sensitive credentials."""
    summary = settings.status_summary()
    lines = [
        f"=== {summary['app_name']} ===",
        "Welcome to Talent Market Scout Agent.",
        "Status: LangGraph workflow and Adzuna tool initialized.",
        f"Configured model: {summary['google_model']}",
        f"Gemini API key configured: {summary['google_api_key_configured']}",
        f"Adzuna credentials configured: {summary['adzuna_configured']}",
    ]
    return "\n".join(lines)


def _display_result(result: dict[str, Any]) -> None:
    """Print the search plan, retrieval counts, attempts, and completion status."""
    plan = result.get("search_plan") or {}
    print("\n--- Search Plan ---")
    print(f"Primary title: {plan.get('primary_title')}")
    print(f"Title variants: {plan.get('title_variants')}")
    print(f"Location: {plan.get('location') or 'India (all locations)'}")
    print(f"Target postings: {plan.get('target_postings')}")

    print("\n--- Retrieval Summary ---")
    print(f"Unique postings retrieved: {result.get('unique_postings_count', 0)}")
    print(f"Total raw postings retrieved: {result.get('total_retrieved', 0)}")
    print(f"Search attempts: {result.get('search_attempts', 0)}")
    print(f"Completion status: {result.get('execution_status')}")
    if result.get("error_message"):
        print(f"Notice: {result['error_message']}")

    brief = result.get("market_brief")
    if isinstance(brief, dict):
        outlook = brief.get("hiring_outlook") or {}
        print("\n--- Talent Market Brief ---")
        print(f"Hiring Outlook: {outlook.get('category')} — {outlook.get('reason')}")
        print(f"Summary: {brief.get('summary')}")


def run_cli(
    request_text: str | None = None,
    *,
    target_postings: int = 15,
) -> int:
    """Run the interactive or single-shot LangGraph CLI demonstration."""
    settings = get_settings()
    print(build_welcome_banner(settings))

    if not settings.google_api_key:
        print(
            "\nLive agent execution is unavailable because GOOGLE_API_KEY is not configured in .env."
        )
        if request_text is None and not sys.stdin.isatty():
            return 0

    if request_text is None:
        if not sys.stdin.isatty():
            return 0
        try:
            request_text = input("\nEnter hiring request (e.g., 'Data Analyst, Bangalore'): ").strip()
        except EOFError:
            return 0
        if not request_text:
            print("No hiring request provided. Exiting.")
            return 0

    thread_id = f"cli-{uuid.uuid4().hex[:8]}"
    print(f"\nStarting LangGraph session (thread_id={thread_id})...")
    result = start_scout_session(
        request_text,
        thread_id=thread_id,
        target_postings=target_postings,
    )

    while "__interrupt__" in result and result["__interrupt__"]:
        interrupt_payload = result["__interrupt__"][0].value
        questions = interrupt_payload.get("questions") or []
        print("\nClarification needed:")
        for idx, question in enumerate(questions, start=1):
            print(f"  {idx}. {question}")
        try:
            answer = input("Your answer: ").strip()
        except EOFError:
            print("Input stream closed before clarification could be provided.")
            return 1
        result = resume_scout_session(answer, thread_id=thread_id)

    _display_result(result)
    return 0


def main() -> int:
    """Parse CLI arguments and launch Talent Market Scout Agent."""
    parser = argparse.ArgumentParser(description="Talent Market Scout Agent CLI")
    parser.add_argument(
        "--request",
        type=str,
        default=None,
        help="Optional hiring request to run immediately.",
    )
    parser.add_argument(
        "--target-postings",
        type=int,
        default=15,
        help="Target number of unique postings to collect (default: 15).",
    )
    args = parser.parse_args()
    return run_cli(request_text=args.request, target_postings=args.target_postings)


if __name__ == "__main__":
    raise SystemExit(main())
