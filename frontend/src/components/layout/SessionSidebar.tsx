import type { SessionSummary } from "../../types/api";

interface SessionSidebarProps {
  sessions: SessionSummary[];
  activeThreadId: string | null;
  onSelectSession: (threadId: string) => void;
}

function formatStatusLabel(status: SessionSummary["status"]): string {
  switch (status) {
    case "interrupted":
      return "Needs Input";
    case "completed":
      return "Completed";
    case "completed_insufficient_sample":
      return "Low Sample";
    case "failed":
      return "Failed";
  }
}

export function SessionSidebar({
  sessions,
  activeThreadId,
  onSelectSession,
}: SessionSidebarProps) {
  return (
    <aside className="sidebar-stack">
      <section className="panel" aria-label="Recent Sessions">
        <div className="panel-header">
          <h2 className="panel-title">Recent Sessions</h2>
          <span className="muted-note">{sessions.length}</span>
        </div>
        {sessions.length === 0 ? (
          <p className="muted-note">
            No sessions yet. Submit a hiring request to start a LangGraph thread.
          </p>
        ) : (
          <div className="session-list">
            {sessions.map((item) => (
              <button
                key={item.thread_id}
                type="button"
                className={`session-item ${
                  activeThreadId === item.thread_id ? "active" : ""
                }`}
                onClick={() => onSelectSession(item.thread_id)}
              >
                <span className="session-item-title">
                  {item.job_title} — {item.location}
                </span>
                <span className="session-item-meta">
                  <span>{formatStatusLabel(item.status)}</span>
                  <span>{item.unique_postings_count} postings</span>
                </span>
              </button>
            ))}
          </div>
        )}
      </section>
    </aside>
  );
}
