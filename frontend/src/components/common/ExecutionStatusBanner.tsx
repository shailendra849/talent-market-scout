interface ExecutionStatusBannerProps {
  isLoading: boolean;
  phaseLabel: string;
  threadId?: string | null;
}

const STAGES = [
  "Preparing hiring request",
  "Planning job search",
  "Retrieving job postings",
  "Analysing market data",
  "Preparing talent market brief",
];

export function ExecutionStatusBanner({
  isLoading,
  phaseLabel,
  threadId,
}: ExecutionStatusBannerProps) {
  if (!isLoading) return null;

  return (
    <section className="panel" aria-live="polite" aria-label="Execution Status">
      <div className="panel-header">
        <h2 className="panel-title">Running Talent Market Scout</h2>
        {threadId && <span className="thread-code">thread: {threadId}</span>}
      </div>
      <p className="panel-description">{phaseLabel}</p>
      <div className="progress-steps">
        {STAGES.map((stage, idx) => (
          <span key={stage} className={`progress-step ${idx === 0 ? "active" : ""}`}>
            {stage}
          </span>
        ))}
      </div>
    </section>
  );
}
