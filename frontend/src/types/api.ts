export type SessionStatus =
  | "interrupted"
  | "completed"
  | "completed_insufficient_sample"
  | "failed";

export type ConfidenceLevel = "High" | "Medium" | "Low";
export type HiringOutlookCategory = "Favourable" | "Competitive" | "Hard to fill";

export interface ScoutStartRequest {
  job_title: string;
  location: string;
  seniority?: string | null;
  employment_type?: string | null;
  work_mode?: string | null;
  currency?: string | null;
  target_postings: number;
}

export interface ClarificationQuestionItem {
  id: string;
  label: string;
  question: string;
  current_value?: string | null;
}

export interface ClarificationAnswerItem {
  id: string;
  answer: string;
}

export interface EmployerCount {
  employer: string;
  posting_count: number;
}

export interface MarketDemandAnalysis {
  total_postings: number;
  recent_postings_count: number;
  recency_window_days: number;
  missing_dates_count: number;
  top_employers: EmployerCount[];
  posting_recency_summary: string;
  title_variations: string[];
  source_coverage_note: string;
}

export interface CompensationAnalysis {
  currency: string | null;
  salary_period: string | null;
  salary_min: number | null;
  salary_max: number | null;
  median_salary: number | null;
  lower_quartile: number | null;
  upper_quartile: number | null;
  salary_disclosure_count: number;
  salary_disclosure_percentage: number;
  comparable_salary_sample_size: number;
  excluded_salary_count: number;
  compensation_limitations: string[];
}

export interface SkillInsight {
  skill_name: string;
  posting_count: number;
  percentage: number;
  confidence: ConfidenceLevel;
}

export interface MarketInsight {
  category: string;
  finding: string;
  evidence_count: number;
  confidence: ConfidenceLevel;
  explanation: string;
}

export interface MarketRecommendations {
  suggested_job_title: string;
  recommended_salary_min: number | null;
  recommended_salary_max: number | null;
  currency: string | null;
  salary_period: string | null;
  top_skills: string[];
  recommendations_reasoning: string;
}

export interface HiringOutlook {
  category: HiringOutlookCategory;
  reason: string;
}

export interface RunNotes {
  original_request: string;
  questions_asked: string[];
  answers_received: string | null;
  postings_analysed: number;
  search_attempts: number;
  assumptions: string[];
  limitations: string[];
  data_sources: string[];
}

export interface TalentMarketBrief {
  role: string;
  location: string | null;
  generated_at: string;
  summary: string;
  demand: MarketDemandAnalysis;
  compensation: CompensationAnalysis;
  skills: SkillInsight[];
  insights: MarketInsight[];
  recommendations: MarketRecommendations;
  hiring_outlook: HiringOutlook;
  run_notes: RunNotes;
}

export interface SessionResponse {
  thread_id: string;
  status: SessionStatus;
  execution_status: string;
  created_at: string;
  updated_at: string;
  request: ScoutStartRequest;
  questions: ClarificationQuestionItem[];
  search_plan: Record<string, unknown> | null;
  unique_postings_count: number;
  total_retrieved: number;
  search_attempts: number;
  market_brief: TalentMarketBrief | null;
  report_markdown: string | null;
  report_json: string | null;
  error_message: string | null;
  search_errors: string[];
  analysis_errors: string[];
}

export interface SessionSummary {
  thread_id: string;
  job_title: string;
  location: string;
  status: SessionStatus;
  unique_postings_count: number;
  updated_at: string;
}

export interface HealthResponse {
  status: "ok";
  app_name: string;
  google_model: string;
  google_api_key_configured: boolean;
  adzuna_configured: boolean;
}
