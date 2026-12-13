import type { HealthResponse } from "../../types/api";

interface HeaderProps {
  health: HealthResponse | null;
  onNewSearch: () => void;
}

export function Header({ health, onNewSearch }: HeaderProps) {
  return (
    <header className="top-header">
      <div className="brand-block">
        <h1 className="brand-title">Talent Market Scout</h1>
        <p className="brand-subtitle">
          Evidence-backed hiring market intelligence powered by LangGraph, Adzuna, and Gemini
        </p>
      </div>
      <div className="header-meta">
        {health && (
          <>
            <span
              className={`status-pill ${health.google_api_key_configured ? "ok" : "warn"}`}
            >
              Gemini: {health.google_api_key_configured ? health.google_model : "Not configured"}
            </span>
            <span className={`status-pill ${health.adzuna_configured ? "ok" : "warn"}`}>
              Adzuna: {health.adzuna_configured ? "Ready" : "Not configured"}
            </span>
          </>
        )}
        <button type="button" className="btn btn-secondary" onClick={onNewSearch}>
          New Search
        </button>
      </div>
    </header>
  );
}
