"""Pydantic schemas for normalized job postings and bounded search results."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class JobPosting(BaseModel):
    """Normalized representation of a job posting retrieved from Adzuna."""

    job_id: str | None = Field(
        default=None,
        description="Original source identifier from Adzuna when available.",
    )
    title: str = Field(
        ...,
        description="Normalized job title.",
    )
    company: str | None = Field(
        default=None,
        description="Hiring company name if disclosed; None when unavailable.",
    )
    location: str | None = Field(
        default=None,
        description="Normalized job location string; None when unavailable.",
    )
    description: str | None = Field(
        default=None,
        description="Cleaned job description snippet or text; None when unavailable.",
    )
    redirect_url: str | None = Field(
        default=None,
        description="Canonical Adzuna posting redirect URL when available.",
    )
    created_at: datetime | None = Field(
        default=None,
        description="Parsed posting creation timestamp (UTC/ISO-8601) when valid.",
    )
    salary_min: float | None = Field(
        default=None,
        description="Minimum disclosed or predicted numeric salary; never fabricated.",
    )
    salary_max: float | None = Field(
        default=None,
        description="Maximum disclosed or predicted numeric salary; never fabricated.",
    )
    salary_is_predicted: bool | None = Field(
        default=None,
        description="Whether Adzuna flagged the salary figure as predicted.",
    )
    contract_type: str | None = Field(
        default=None,
        description="Contract type (e.g., permanent, contract) when provided.",
    )
    contract_time: str | None = Field(
        default=None,
        description="Contract time (e.g., full_time, part_time) when provided.",
    )
    category: str | None = Field(
        default=None,
        description="Normalized job category label when provided.",
    )


class JobSearchResult(BaseModel):
    """Bounded result container returned by the Adzuna job search service."""

    query: str = Field(..., description="Job title or search query executed.")
    location: str | None = Field(
        default=None,
        description="Location filter applied to the search, if any.",
    )
    page: int = Field(..., ge=1, description="Starting 1-indexed page requested.")
    pages_fetched: int = Field(
        ...,
        ge=0,
        description="Actual number of API pages fetched within bounded limits.",
    )
    results_per_page: int = Field(
        ...,
        ge=1,
        description="Requested number of results per page.",
    )
    total_available: int | None = Field(
        default=None,
        ge=0,
        description="Total matching count reported by Adzuna, if provided.",
    )
    raw_count: int = Field(
        ...,
        ge=0,
        description="Number of raw postings returned prior to deduplication.",
    )
    deduplicated_count: int = Field(
        ...,
        ge=0,
        description="Number of unique normalized postings after deduplication.",
    )
    postings: list[JobPosting] = Field(
        default_factory=list,
        description="Normalized and deduplicated job postings.",
    )
    is_bounded_sample: bool = Field(
        default=True,
        description="Indicates results represent a bounded API sample, not the full market.",
    )


class SearchPlan(BaseModel):
    """Structured search plan guiding Adzuna job retrieval."""

    primary_title: str = Field(..., description="Primary job title to search.")
    title_variants: list[str] = Field(
        default_factory=list,
        description="Alternative or broader job title queries for fallback attempts.",
    )
    location: str | None = Field(
        default=None,
        description="Target location filter for Adzuna.",
    )
    seniority: str | None = Field(
        default=None,
        description="Optional seniority preference.",
    )
    employment_type: str | None = Field(
        default=None,
        description="Optional employment or contract type preference.",
    )
    target_postings: int = Field(
        ...,
        ge=1,
        description="Target minimum number of unique job postings.",
    )
    results_per_page: int = Field(
        ...,
        ge=1,
        le=50,
        description="Number of postings requested per Adzuna API page.",
    )
    strategy: str = Field(
        ...,
        description="Human-readable summary of the planned search and broadening strategy.",
    )


ConfidenceLevel = Literal["High", "Medium", "Low"]
HiringOutlookCategory = Literal["Favourable", "Competitive", "Hard to fill"]


class EmployerCount(BaseModel):
    """Posting count for a normalized hiring employer."""

    employer: str = Field(..., description="Normalized employer name.")
    posting_count: int = Field(..., ge=1, description="Number of unique postings.")


class MarketDemandAnalysis(BaseModel):
    """Demand and volume metrics derived from unique retrieved postings."""

    total_postings: int = Field(..., ge=0, description="Unique postings analysed.")
    recent_postings_count: int = Field(
        ...,
        ge=0,
        description="Postings created within the configured recency window.",
    )
    recency_window_days: int = Field(
        default=7,
        ge=1,
        description="Configured recency window in days.",
    )
    missing_dates_count: int = Field(
        default=0,
        ge=0,
        description="Number of postings missing a valid created_at timestamp.",
    )
    top_employers: list[EmployerCount] = Field(
        default_factory=list,
        description="Top hiring employers ranked by unique posting count.",
    )
    posting_recency_summary: str = Field(
        ...,
        description="Human-readable summary of posting recency and missing dates.",
    )
    title_variations: list[str] = Field(
        default_factory=list,
        description="Distinct job title variations observed in the sample.",
    )
    source_coverage_note: str = Field(
        ...,
        description="Explicit distinction between retrieved sample and total market.",
    )


class CompensationAnalysis(BaseModel):
    """Deterministic compensation statistics from compatible salary records."""

    currency: str | None = Field(
        default=None,
        description="Consistent salary currency (e.g., INR) or None if unavailable.",
    )
    salary_period: str | None = Field(
        default=None,
        description="Consistent salary period (e.g., annual) or None if unestablished.",
    )
    salary_min: float | None = Field(
        default=None,
        description="Minimum observed comparable salary.",
    )
    salary_max: float | None = Field(
        default=None,
        description="Maximum observed comparable salary.",
    )
    median_salary: float | None = Field(
        default=None,
        description="Median of comparable posting-level salary observations.",
    )
    lower_quartile: float | None = Field(
        default=None,
        description="Lower quartile (Q1) using inclusive linear interpolation.",
    )
    upper_quartile: float | None = Field(
        default=None,
        description="Upper quartile (Q3) using inclusive linear interpolation.",
    )
    salary_disclosure_count: int = Field(
        ...,
        ge=0,
        description="Number of relevant postings with any valid disclosed salary.",
    )
    salary_disclosure_percentage: float = Field(
        ...,
        ge=0.0,
        le=100.0,
        description="Percentage of relevant postings with valid disclosed salary.",
    )
    comparable_salary_sample_size: int = Field(
        ...,
        ge=0,
        description="Number of postings included in comparable statistical calculations.",
    )
    excluded_salary_count: int = Field(
        default=0,
        ge=0,
        description="Postings excluded due to incompatible or unknown currency/period.",
    )
    compensation_limitations: list[str] = Field(
        default_factory=list,
        description="Transparent caveats on salary coverage, exclusions, and assumptions.",
    )


class SkillInsight(BaseModel):
    """Normalized skill demand frequency across analysed postings."""

    skill_name: str = Field(..., description="Canonical normalized skill name.")
    posting_count: int = Field(
        ...,
        ge=1,
        description="Number of unique postings mentioning this skill (at most 1 per posting).",
    )
    percentage: float = Field(
        ...,
        ge=0.0,
        le=100.0,
        description="Percentage of analysed postings mentioning this skill.",
    )
    confidence: ConfidenceLevel = Field(
        ...,
        description="Evidence-based confidence tag for this skill insight.",
    )


class MarketInsight(BaseModel):
    """Evidence-backed market insight with supporting count and confidence."""

    category: str = Field(..., description="Dimension (Demand, Compensation, Skills).")
    finding: str = Field(..., description="Concise evidence-backed finding.")
    evidence_count: int = Field(
        ...,
        ge=0,
        description="Number of supporting postings for this finding.",
    )
    confidence: ConfidenceLevel = Field(
        ...,
        description="Evidence-based confidence level (High, Medium, Low).",
    )
    explanation: str = Field(
        ...,
        description="Why this finding and confidence tag were assigned.",
    )


class MarketRecommendations(BaseModel):
    """Actionable hiring recommendations grounded in observed market data."""

    suggested_job_title: str = Field(..., description="Recommended primary job title.")
    recommended_salary_min: float | None = Field(
        default=None,
        description="Recommended lower salary bound (Q1) or None if insufficient data.",
    )
    recommended_salary_max: float | None = Field(
        default=None,
        description="Recommended upper salary bound (Q3) or None if insufficient data.",
    )
    currency: str | None = Field(
        default=None,
        description="Currency of the recommended salary band, if applicable.",
    )
    salary_period: str | None = Field(
        default=None,
        description="Period of the recommended salary band, if applicable.",
    )
    top_skills: list[str] = Field(
        default_factory=list,
        description="Top skills recommended for highlighting in the job description.",
    )
    recommendations_reasoning: str = Field(
        ...,
        description="Explanation of recommendations and any salary data caveats.",
    )


class HiringOutlook(BaseModel):
    """Evidence-based hiring market outlook classification."""

    category: HiringOutlookCategory = Field(
        ...,
        description="Exactly one of: Favourable, Competitive, Hard to fill.",
    )
    reason: str = Field(
        ...,
        description="One-line evidence-based explanation for the classification.",
    )


class RunNotes(BaseModel):
    """Audit trail of the agent execution, assumptions, and limitations."""

    original_request: str = Field(..., description="Original user hiring request.")
    questions_asked: list[str] = Field(
        default_factory=list,
        description="Clarification questions asked during HITL.",
    )
    answers_received: str | None = Field(
        default=None,
        description="Formatted summary of user clarification answers.",
    )
    postings_analysed: int = Field(
        ...,
        ge=0,
        description="Number of unique postings analysed.",
    )
    search_attempts: int = Field(
        ...,
        ge=0,
        description="Total search attempts executed.",
    )
    assumptions: list[str] = Field(
        default_factory=list,
        description="Explicit analytical assumptions (e.g., currency, period, recency).",
    )
    limitations: list[str] = Field(
        default_factory=list,
        description="Sample, missing-data, or batching limitations.",
    )
    data_sources: list[str] = Field(
        default_factory=list,
        description="Data sources used (e.g., Adzuna Jobs API - India).",
    )


class TalentMarketBrief(BaseModel):
    """Root validated Pydantic report for the Talent Market Scout Agent."""

    role: str = Field(..., description="Target hiring role.")
    location: str | None = Field(default=None, description="Target hiring location.")
    generated_at: datetime = Field(..., description="UTC timestamp of report generation.")
    summary: str = Field(..., description="2-3 concise sentences summarizing the market.")
    demand: MarketDemandAnalysis
    compensation: CompensationAnalysis
    skills: list[SkillInsight] = Field(default_factory=list)
    insights: list[MarketInsight] = Field(default_factory=list)
    recommendations: MarketRecommendations
    hiring_outlook: HiringOutlook
    run_notes: RunNotes


class PostingSkillExtraction(BaseModel):
    """Structured LLM output for skills extracted from a single job posting."""

    job_id: str = Field(..., description="Posting identifier preserved from batch input.")
    skills: list[str] = Field(
        default_factory=list,
        description="Technical and professional skills mentioned in the posting.",
    )


class BatchSkillExtractionResult(BaseModel):
    """Structured LLM output for a batch of job postings."""

    extractions: list[PostingSkillExtraction] = Field(default_factory=list)


class NarrativeSynthesisResult(BaseModel):
    """Structured LLM output for market summary and qualitative explanations."""

    summary: str = Field(
        ...,
        description="2-3 concise sentences summarizing the observed hiring market.",
    )
    recommendations_reasoning: str = Field(
        ...,
        description="Short explanation of the suggested title, skills, and salary band.",
    )
    outlook_reason: str = Field(
        ...,
        description="One-line evidence-based explanation supporting the hiring outlook.",
    )
