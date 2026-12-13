import { triggerFileDownload } from "../../services/api";

interface ReportViewerProps {
  threadId: string;
  reportMarkdown: string | null;
  reportJson: string | null;
}

export function ReportViewer({
  threadId,
  reportMarkdown,
  reportJson,
}: ReportViewerProps) {
  if (!reportMarkdown && !reportJson) {
    return null;
  }

  return (
    <section className="panel" aria-label="Generated Report">
      <div className="panel-header">
        <div>
          <h3 className="panel-title">Talent Market Brief Report</h3>
          <span className="muted-note">
            Generated from session <span className="thread-code">{threadId}</span>
          </span>
        </div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          {reportMarkdown && (
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() =>
                triggerFileDownload(
                  reportMarkdown,
                  `talent-market-brief-${threadId}.md`,
                  "text/markdown;charset=utf-8"
                )
              }
            >
              Download Markdown
            </button>
          )}
          {reportJson && (
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() =>
                triggerFileDownload(
                  reportJson,
                  `talent-market-brief-${threadId}.json`,
                  "application/json;charset=utf-8"
                )
              }
            >
              Download JSON
            </button>
          )}
        </div>
      </div>

      {reportMarkdown && (
        <pre className="markdown-preview" aria-label="Markdown Report Content">
          {reportMarkdown}
        </pre>
      )}
    </section>
  );
}
