import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import type { HealthResponse, SessionResponse } from "./types/api";

const mockHealth: HealthResponse = {
  status: "ok",
  app_name: "Talent Market Scout Agent",
  google_model: "gemini-2.5-flash",
  google_api_key_configured: true,
  adzuna_configured: true,
};

function makeCompletedSession(threadId = "scout-test-001"): SessionResponse {
  return {
    thread_id: threadId,
    status: "completed",
    execution_status: "completed",
    created_at: "2026-12-12T00:00:00Z",
    updated_at: "2026-12-12T00:01:00Z",
    request: {
      job_title: "Data Analyst",
      location: "Bangalore",
      target_postings: 15,
    },
    questions: [],
    search_plan: { primary_title: "Data Analyst" },
    unique_postings_count: 12,
    total_retrieved: 15,
    search_attempts: 1,
    market_brief: {
      role: "Data Analyst",
      location: "Bangalore",
      generated_at: "2026-12-12T00:01:00Z",
      summary: "Active Data Analyst market in Bangalore with strong SQL demand.",
      demand: {
        total_postings: 12,
        recent_postings_count: 5,
        recency_window_days: 7,
        missing_dates_count: 0,
        top_employers: [{ employer: "Acme Analytics", posting_count: 3 }],
        posting_recency_summary: "5 of 12 within last 7 days.",
        title_variations: ["Data Analyst"],
        source_coverage_note: "Bounded Adzuna India API sample.",
      },
      compensation: {
        currency: "INR",
        salary_period: "annual",
        salary_min: 700000,
        salary_max: 1400000,
        median_salary: 1000000,
        lower_quartile: 850000,
        upper_quartile: 1200000,
        salary_disclosure_count: 6,
        salary_disclosure_percentage: 50.0,
        comparable_salary_sample_size: 6,
        excluded_salary_count: 0,
        compensation_limitations: ["Assumes annual INR."],
      },
      skills: [
        { skill_name: "SQL", posting_count: 9, percentage: 75.0, confidence: "Medium" },
      ],
      insights: [
        {
          category: "Demand",
          finding: "12 unique postings retrieved.",
          evidence_count: 12,
          confidence: "Medium",
          explanation: "Based on 12 unique postings.",
        },
      ],
      recommendations: {
        suggested_job_title: "Data Analyst",
        recommended_salary_min: 850000,
        recommended_salary_max: 1200000,
        currency: "INR",
        salary_period: "annual",
        top_skills: ["SQL"],
        recommendations_reasoning: "Derived from Q1-Q3 observed range.",
      },
      hiring_outlook: {
        category: "Competitive",
        reason: "Moderate activity across employers.",
      },
      run_notes: {
        original_request: "Data Analyst, Bangalore",
        questions_asked: [],
        answers_received: null,
        postings_analysed: 12,
        search_attempts: 1,
        assumptions: [],
        limitations: [],
        data_sources: ["Adzuna Jobs API (India)"],
      },
    },
    report_markdown: "# Talent Market Brief: Data Analyst\n\nSummary text.",
    report_json: '{"role":"Data Analyst"}',
    error_message: null,
    search_errors: [],
    analysis_errors: [],
  };
}

describe("Talent Market Scout App", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("renders application and validates required hiring fields", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/health")) {
        return new Response(JSON.stringify(mockHealth), { status: 200 });
      }
      return new Response(JSON.stringify([]), { status: 200 });
    });

    render(<App />);
    expect(await screen.findByText("Talent Market Scout")).toBeInTheDocument();

    const submitBtn = screen.getByRole("button", { name: "Scout Talent Market" });
    await userEvent.click(submitBtn);

    expect(screen.getByText("Job title / role is required.")).toBeInTheDocument();
    expect(screen.getByText("Location is required.")).toBeInTheDocument();
  });

  it("handles loading, clear search completion, dashboard rendering, and report downloads", async () => {
    const completed = makeCompletedSession();
    let resolvePost!: (val: Response) => void;
    const postPromise = new Promise<Response>((res) => {
      resolvePost = res;
    });

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/api/health")) {
        return new Response(JSON.stringify(mockHealth), { status: 200 });
      }
      if (url.endsWith("/api/sessions") && init?.method === "POST") {
        return postPromise;
      }
      return new Response(JSON.stringify([]), { status: 200 });
    });

    const createObjectUrlSpy = vi.fn(() => "blob:mock-url");
    const revokeObjectUrlSpy = vi.fn();
    globalThis.URL.createObjectURL = createObjectUrlSpy;
    globalThis.URL.revokeObjectURL = revokeObjectUrlSpy;
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    render(<App />);
    await userEvent.type(screen.getByLabelText(/Job title \/ role/i), "Data Analyst");
    await userEvent.type(screen.getByLabelText(/Location/i), "Bangalore");
    await userEvent.click(screen.getByRole("button", { name: "Scout Talent Market" }));

    expect(await screen.findByText("Running Talent Market Scout")).toBeInTheDocument();

    resolvePost(new Response(JSON.stringify(completed), { status: 200 }));

    expect(
      await screen.findByText(/Market Brief: Data Analyst — Bangalore/i)
    ).toBeInTheDocument();
    expect(screen.getByText("Acme Analytics")).toBeInTheDocument();
    expect(screen.getAllByText("SQL").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("Competitive")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Download Markdown" }));
    await userEvent.click(screen.getByRole("button", { name: "Download JSON" }));
    expect(createObjectUrlSpy).toHaveBeenCalledTimes(2);
    expect(clickSpy).toHaveBeenCalledTimes(2);
  });

  it("renders multiple clarification questions and resumes with the same thread_id", async () => {
    const interrupted: SessionResponse = {
      ...makeCompletedSession("scout-hitl-999"),
      status: "interrupted",
      execution_status: "clarification_needed",
      market_brief: null,
      report_markdown: null,
      report_json: null,
      questions: [
        {
          id: "job_title",
          label: "Role / Specialization",
          question: "Which engineering discipline do you mean for 'Engineer'?",
          current_value: "Engineer",
        },
        {
          id: "location",
          label: "Target Location",
          question: "Do you mean all of Texas or a specific city?",
          current_value: "Texas",
        },
      ],
    };
    const resumed = makeCompletedSession("scout-hitl-999");

    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/api/health")) {
        return new Response(JSON.stringify(mockHealth), { status: 200 });
      }
      if (url.endsWith("/api/sessions") && init?.method === "POST") {
        return new Response(JSON.stringify(interrupted), { status: 200 });
      }
      if (url.endsWith("/api/sessions/scout-hitl-999/resume") && init?.method === "POST") {
        return new Response(JSON.stringify(resumed), { status: 200 });
      }
      return new Response(JSON.stringify([]), { status: 200 });
    });

    render(<App />);
    await userEvent.type(screen.getByLabelText(/Job title \/ role/i), "Engineer");
    await userEvent.type(screen.getByLabelText(/Location/i), "Texas");
    await userEvent.click(screen.getByRole("button", { name: "Scout Talent Market" }));

    expect(await screen.findByText("Clarification Required")).toBeInTheDocument();
    expect(
      screen.getByText("Which engineering discipline do you mean for 'Engineer'?")
    ).toBeInTheDocument();
    expect(
      screen.getByText("Do you mean all of Texas or a specific city?")
    ).toBeInTheDocument();

    // Validate required answers before resuming
    await userEvent.click(screen.getByRole("button", { name: "Submit Answers & Resume" }));
    expect(screen.getAllByText("Please provide an answer before resuming.")).toHaveLength(2);

    await userEvent.type(screen.getByLabelText(/Question 1/i), "Software Engineer");
    await userEvent.type(screen.getByLabelText(/Question 2/i), "Austin, Texas");
    await userEvent.click(screen.getByRole("button", { name: "Submit Answers & Resume" }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/sessions/scout-hitl-999/resume",
        expect.objectContaining({ method: "POST" })
      );
    });
    expect(
      await screen.findByText(/Market Brief: Data Analyst — Bangalore/i)
    ).toBeInTheDocument();
  });

  it("displays backend error states cleanly", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/api/health")) {
        return new Response(JSON.stringify(mockHealth), { status: 200 });
      }
      if (url.endsWith("/api/sessions") && init?.method === "POST") {
        return new Response(JSON.stringify({ detail: "Adzuna rate limit exceeded." }), {
          status: 429,
        });
      }
      return new Response(JSON.stringify([]), { status: 200 });
    });

    render(<App />);
    await userEvent.type(screen.getByLabelText(/Job title \/ role/i), "Data Analyst");
    await userEvent.type(screen.getByLabelText(/Location/i), "Bangalore");
    await userEvent.click(screen.getByRole("button", { name: "Scout Talent Market" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Adzuna rate limit exceeded.");
  });
});
