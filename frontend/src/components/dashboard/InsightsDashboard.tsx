import type { HiringOutlookCategory, TalentMarketBrief } from "../../types/api";

interface InsightsDashboardProps {
  brief: TalentMarketBrief;
  threadId: string;
  searchAttempts: number;
  executionStatus: string;
}

function outlookBadgeClass(category: HiringOutlookCategory): string {
  if (category === "Favourable") return "badge badge-favourable";
  if (category === "Competitive") return "badge badge-competitive";
  return "badge badge-hard";
}

function confidenceBadgeClass(level: "High" | "Medium" | "Low"): string {
  return `badge badge-${level.toLowerCase()}`;
}

function formatMoney(value: number | null, currency: string | null): string {
  if (value === null) return "Not available";
  const prefix = currency ? `${currency} ` : "";
  return `${prefix}${value.toLocaleString("en-IN", { maximumFractionDigits: 0 })}`;
}

export function InsightsDashboard({
  brief,
  threadId,
  searchAttempts,
  executionStatus,
}: InsightsDashboardProps) {
  const { demand, compensation, skills, insights, recommendations, hiring_outlook } = brief;
  const maxEmployerCount = Math.max(
    1,
    ...demand.top_employers.map((item) => item.posting_count)
  );
  const maxSkillCount = Math.max(1, ...skills.map((item) => item.posting_count));

  const hasComparableSalary =
    compensation.comparable_salary_sample_size > 0 && compensation.median_salary !== null;

  return (
    <div className="main-stack" aria-label="Market Insights">
      <section className="panel">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">
              Market Brief: {brief.role} — {brief.location ?? "India (all locations)"}
            </h2>
            <span className="muted-note">
              Thread <span className="thread-code">{threadId}</span> · {searchAttempts} search
              attempt(s) · Status: {executionStatus}
            </span>
          </div>
          <span className={outlookBadgeClass(hiring_outlook.category)}>
            {hiring_outlook.category}
          </span>
        </div>
        <p style={{ margin: "0 0 8px", fontWeight: 500 }}>{hiring_outlook.reason}</p>
        <p style={{ margin: 0, color: "var(--text-secondary)" }}>{brief.summary}</p>
      </section>

      <div className="kpi-grid">
        <div className="kpi-card">
          <div className="kpi-label">Unique Postings Analysed</div>
          <div className="kpi-value">{demand.total_postings}</div>
          <div className="kpi-sub">Bounded Adzuna sample</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Recent Postings</div>
          <div className="kpi-value">{demand.recent_postings_count}</div>
          <div className="kpi-sub">
            Last {demand.recency_window_days} days ({demand.missing_dates_count} undated)
          </div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Salary Disclosure Rate</div>
          <div className="kpi-value">{compensation.salary_disclosure_percentage}%</div>
          <div className="kpi-sub">
            {compensation.salary_disclosure_count} disclosed / {compensation.comparable_salary_sample_size} comparable
          </div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Median Salary</div>
          <div className="kpi-value">
            {hasComparableSalary
              ? formatMoney(compensation.median_salary, compensation.currency)
              : "Not available"}
          </div>
          <div className="kpi-sub">
            {hasComparableSalary
              ? `Range: ${formatMoney(compensation.salary_min, null)} – ${formatMoney(compensation.salary_max, null)} (${compensation.salary_period})`
              : "Insufficient compatible salary data"}
          </div>
        </div>
      </div>

      <div className="two-col-grid">
        <section className="panel">
          <div className="panel-header">
            <h3 className="panel-title">Top Hiring Employers</h3>
          </div>
          {demand.top_employers.length === 0 ? (
            <p className="muted-note">No employer names disclosed in retrieved postings.</p>
          ) : (
            <table className="data-table">
              <thead>
                <tr>
                  <th>Employer</th>
                  <th className="num">Postings</th>
                </tr>
              </thead>
              <tbody>
                {demand.top_employers.map((emp) => (
                  <tr key={emp.employer}>
                    <td>
                      <div>{emp.employer}</div>
                      <div className="bar-track">
                        <div
                          className="bar-fill"
                          style={{ width: `${(emp.posting_count / maxEmployerCount) * 100}%` }}
                        />
                      </div>
                    </td>
                    <td className="num">{emp.posting_count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <p className="muted-note" style={{ marginTop: 10 }}>
            {demand.source_coverage_note}
          </p>
        </section>

        <section className="panel">
          <div className="panel-header">
            <h3 className="panel-title">Most Requested Skills</h3>
          </div>
          {skills.length === 0 ? (
            <p className="muted-note">No skills extracted from available job descriptions.</p>
          ) : (
            <table className="data-table">
              <thead>
                <tr>
                  <th>Skill</th>
                  <th className="num">Postings</th>
                  <th className="num">Share</th>
                  <th>Confidence</th>
                </tr>
              </thead>
              <tbody>
                {skills.map((skill) => (
                  <tr key={skill.skill_name}>
                    <td>
                      <div>{skill.skill_name}</div>
                      <div className="bar-track">
                        <div
                          className="bar-fill"
                          style={{ width: `${(skill.posting_count / maxSkillCount) * 100}%` }}
                        />
                      </div>
                    </td>
                    <td className="num">{skill.posting_count}</td>
                    <td className="num">{skill.percentage}%</td>
                    <td>
                      <span className={confidenceBadgeClass(skill.confidence)}>
                        {skill.confidence}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      </div>

      <div className="two-col-grid">
        <section className="panel">
          <div className="panel-header">
            <h3 className="panel-title">Confidence-Tagged Findings</h3>
          </div>
          {insights.length === 0 ? (
            <p className="muted-note">No insights generated.</p>
          ) : (
            <div className="clarification-list">
              {insights.map((item, idx) => (
                <div key={`${item.category}-${idx}`} className="clarification-card">
                  <div
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      gap: 8,
                      marginBottom: 4,
                    }}
                  >
                    <strong>{item.category}</strong>
                    <span className={confidenceBadgeClass(item.confidence)}>
                      {item.confidence} ({item.evidence_count})
                    </span>
                  </div>
                  <div style={{ marginBottom: 4 }}>{item.finding}</div>
                  <div className="muted-note">{item.explanation}</div>
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="panel">
          <div className="panel-header">
            <h3 className="panel-title">Hiring Recommendations</h3>
          </div>
          <table className="data-table">
            <tbody>
              <tr>
                <th>Suggested Job Title</th>
                <td>{recommendations.suggested_job_title}</td>
              </tr>
              <tr>
                <th>Recommended Salary Band</th>
                <td>
                  {recommendations.recommended_salary_min !== null &&
                  recommendations.recommended_salary_max !== null
                    ? `${formatMoney(recommendations.recommended_salary_min, recommendations.currency)} – ${formatMoney(recommendations.recommended_salary_max, null)} (${recommendations.salary_period})`
                    : "Not available"}
                </td>
              </tr>
              <tr>
                <th>Top Skills to Highlight</th>
                <td>
                  {recommendations.top_skills.length > 0
                    ? recommendations.top_skills.join(", ")
                    : "Not available"}
                </td>
              </tr>
            </tbody>
          </table>
          <p className="muted-note" style={{ marginTop: 10 }}>
            {recommendations.recommendations_reasoning}
          </p>
          {compensation.compensation_limitations.length > 0 && (
            <p className="muted-note" style={{ marginTop: 6 }}>
              {compensation.compensation_limitations.join(" ")}
            </p>
          )}
        </section>
      </div>
    </div>
  );
}
