import { useState } from "react";
import type { FormEvent } from "react";
import type { ScoutStartRequest } from "../../types/api";

interface HiringRequestFormProps {
  isSubmitting: boolean;
  onSubmit: (payload: ScoutStartRequest) => Promise<void> | void;
}

export function HiringRequestForm({ isSubmitting, onSubmit }: HiringRequestFormProps) {
  const [jobTitle, setJobTitle] = useState("");
  const [location, setLocation] = useState("");
  const [seniority, setSeniority] = useState("");
  const [employmentType, setEmploymentType] = useState("");
  const [workMode, setWorkMode] = useState("");
  const [currency, setCurrency] = useState("INR");
  const [targetPostings, setTargetPostings] = useState("15");
  const [errors, setErrors] = useState<{ jobTitle?: string; location?: string; targetPostings?: string }>({});

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (isSubmitting) return;

    const nextErrors: { jobTitle?: string; location?: string; targetPostings?: string } = {};
    if (!jobTitle.trim()) {
      nextErrors.jobTitle = "Job title / role is required.";
    }
    if (!location.trim()) {
      nextErrors.location = "Location is required.";
    }
    const parsedTarget = Number(targetPostings);
    if (!Number.isInteger(parsedTarget) || parsedTarget < 1 || parsedTarget > 50) {
      nextErrors.targetPostings = "Target postings must be a whole number between 1 and 50.";
    }

    setErrors(nextErrors);
    if (Object.keys(nextErrors).length > 0) {
      return;
    }

    await onSubmit({
      job_title: jobTitle.trim(),
      location: location.trim(),
      seniority: seniority || null,
      employment_type: employmentType || null,
      work_mode: workMode || null,
      currency: currency || "INR",
      target_postings: parsedTarget,
    });
  };

  return (
    <section className="panel" aria-label="Hiring Request Form">
      <div className="panel-header">
        <h2 className="panel-title">New Hiring Request</h2>
      </div>
      <p className="panel-description">
        Enter role details to retrieve live Adzuna India postings, clarify ambiguities if needed,
        and generate a validated market brief.
      </p>
      <form onSubmit={handleSubmit} noValidate>
        <div className="form-grid">
          <div className="field-group">
            <label className="field-label" htmlFor="job-title">
              Job title / role<span className="required-mark">*</span>
            </label>
            <input
              id="job-title"
              name="job_title"
              type="text"
              className="field-input"
              placeholder="e.g., Data Analyst"
              value={jobTitle}
              onChange={(e) => setJobTitle(e.target.value)}
              disabled={isSubmitting}
            />
            {errors.jobTitle && <span className="field-error">{errors.jobTitle}</span>}
          </div>

          <div className="field-group">
            <label className="field-label" htmlFor="location">
              Location<span className="required-mark">*</span>
            </label>
            <input
              id="location"
              name="location"
              type="text"
              className="field-input"
              placeholder="e.g., Bangalore"
              value={location}
              onChange={(e) => setLocation(e.target.value)}
              disabled={isSubmitting}
            />
            {errors.location && <span className="field-error">{errors.location}</span>}
          </div>

          <div className="field-group">
            <label className="field-label" htmlFor="seniority">
              Seniority (optional)
            </label>
            <select
              id="seniority"
              name="seniority"
              className="field-select"
              value={seniority}
              onChange={(e) => setSeniority(e.target.value)}
              disabled={isSubmitting}
            >
              <option value="">Any / Let agent clarify</option>
              <option value="Junior">Junior</option>
              <option value="Mid-level">Mid-level</option>
              <option value="Senior">Senior</option>
              <option value="Lead">Lead</option>
            </select>
          </div>

          <div className="field-group">
            <label className="field-label" htmlFor="employment-type">
              Employment type (optional)
            </label>
            <select
              id="employment-type"
              name="employment_type"
              className="field-select"
              value={employmentType}
              onChange={(e) => setEmploymentType(e.target.value)}
              disabled={isSubmitting}
            >
              <option value="">Any</option>
              <option value="full_time">Full-time</option>
              <option value="part_time">Part-time</option>
              <option value="contract">Contract</option>
              <option value="permanent">Permanent</option>
            </select>
          </div>

          <div className="field-group">
            <label className="field-label" htmlFor="work-mode">
              Work arrangement (optional)
            </label>
            <select
              id="work-mode"
              name="work_mode"
              className="field-select"
              value={workMode}
              onChange={(e) => setWorkMode(e.target.value)}
              disabled={isSubmitting}
            >
              <option value="">Any</option>
              <option value="onsite">On-site</option>
              <option value="hybrid">Hybrid</option>
              <option value="remote">Remote</option>
            </select>
          </div>

          <div className="field-group">
            <label className="field-label" htmlFor="currency">
              Currency preference (optional)
            </label>
            <select
              id="currency"
              name="currency"
              className="field-select"
              value={currency}
              onChange={(e) => setCurrency(e.target.value)}
              disabled={isSubmitting}
            >
              <option value="INR">INR</option>
              <option value="USD">USD</option>
            </select>
          </div>

          <div className="field-group">
            <label className="field-label" htmlFor="target-postings">
              Target unique postings
            </label>
            <input
              id="target-postings"
              name="target_postings"
              type="number"
              min={1}
              max={50}
              className="field-input"
              value={targetPostings}
              onChange={(e) => setTargetPostings(e.target.value)}
              disabled={isSubmitting}
            />
            {errors.targetPostings && (
              <span className="field-error">{errors.targetPostings}</span>
            )}
          </div>
        </div>

        <div className="form-actions">
          <span className="muted-note">
            Ambiguous roles or broad regions will pause for clarification before searching.
          </span>
          <button type="submit" className="btn btn-primary" disabled={isSubmitting}>
            {isSubmitting ? "Scouting Market..." : "Scout Talent Market"}
          </button>
        </div>
      </form>
    </section>
  );
}
