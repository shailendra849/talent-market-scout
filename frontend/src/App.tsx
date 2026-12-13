import { useEffect, useState } from "react";
import { ClarificationPanel } from "./components/clarification/ClarificationPanel";
import { ExecutionStatusBanner } from "./components/common/ExecutionStatusBanner";
import { InsightsDashboard } from "./components/dashboard/InsightsDashboard";
import { HiringRequestForm } from "./components/forms/HiringRequestForm";
import { Header } from "./components/layout/Header";
import { SessionSidebar } from "./components/layout/SessionSidebar";
import { ReportViewer } from "./components/reports/ReportViewer";
import {
  fetchHealth,
  fetchSession,
  fetchSessions,
  resumeScoutSession,
  startScoutSession,
} from "./services/api";
import type {
  ClarificationAnswerItem,
  HealthResponse,
  ScoutStartRequest,
  SessionResponse,
  SessionSummary,
} from "./types/api";

export function App() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [activeSession, setActiveSession] = useState<SessionResponse | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [loadingLabel, setLoadingLabel] = useState("");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [formResetKey, setFormResetKey] = useState(0);

  const refreshSidebar = async () => {
    try {
      const list = await fetchSessions();
      setSessions(list);
    } catch {
      // Non-fatal sidebar refresh failure
    }
  };

  useEffect(() => {
    void (async () => {
      try {
        const [healthData, sessionList] = await Promise.all([
          fetchHealth(),
          fetchSessions(),
        ]);
        setHealth(healthData);
        setSessions(sessionList);
      } catch (err) {
        setErrorMessage(
          err instanceof Error
            ? err.message
            : "Failed to connect to Talent Market Scout backend."
        );
      }
    })();
  }, []);

  const handleStartSession = async (payload: ScoutStartRequest) => {
    setIsLoading(true);
    setLoadingLabel(
      `Scouting ${payload.job_title} in ${payload.location} via LangGraph and Adzuna...`
    );
    setErrorMessage(null);

    try {
      const session = await startScoutSession(payload);
      setActiveSession(session);
      if (session.status === "failed" && session.error_message) {
        setErrorMessage(session.error_message);
      }
      await refreshSidebar();
    } catch (err) {
      setErrorMessage(
        err instanceof Error ? err.message : "Failed to start hiring market search."
      );
    } finally {
      setIsLoading(false);
    }
  };

  const handleResumeSession = async (answers: ClarificationAnswerItem[]) => {
    if (!activeSession) return;
    setIsLoading(true);
    setLoadingLabel(
      `Resuming LangGraph checkpoint (thread ${activeSession.thread_id}) with your answers...`
    );
    setErrorMessage(null);

    try {
      const updated = await resumeScoutSession(activeSession.thread_id, answers);
      setActiveSession(updated);
      if (updated.status === "failed" && updated.error_message) {
        setErrorMessage(updated.error_message);
      }
      await refreshSidebar();
    } catch (err) {
      setErrorMessage(
        err instanceof Error ? err.message : "Failed to resume interrupted session."
      );
    } finally {
      setIsLoading(false);
    }
  };

  const handleSelectSession = async (threadId: string) => {
    setIsLoading(true);
    setLoadingLabel(`Loading session ${threadId}...`);
    setErrorMessage(null);
    try {
      const session = await fetchSession(threadId);
      setActiveSession(session);
      if (session.status === "failed" && session.error_message) {
        setErrorMessage(session.error_message);
      }
    } catch (err) {
      setErrorMessage(
        err instanceof Error ? err.message : "Failed to load selected session."
      );
    } finally {
      setIsLoading(false);
    }
  };

  const handleNewSearch = () => {
    setActiveSession(null);
    setErrorMessage(null);
    setFormResetKey((k) => k + 1);
  };

  return (
    <div className="app-shell">
      <Header health={health} onNewSearch={handleNewSearch} />

      <div className="workspace-layout">
        <SessionSidebar
          sessions={sessions}
          activeThreadId={activeSession?.thread_id ?? null}
          onSelectSession={handleSelectSession}
        />

        <main className="main-stack">
          <HiringRequestForm
            key={formResetKey}
            isSubmitting={isLoading}
            onSubmit={handleStartSession}
          />

          {errorMessage && (
            <div className="alert alert-error" role="alert">
              {errorMessage}
            </div>
          )}

          <ExecutionStatusBanner
            isLoading={isLoading}
            phaseLabel={loadingLabel}
            threadId={activeSession?.thread_id}
          />

          {!isLoading &&
            activeSession &&
            activeSession.status === "interrupted" &&
            activeSession.questions.length > 0 && (
              <ClarificationPanel
                threadId={activeSession.thread_id}
                questions={activeSession.questions}
                isSubmitting={isLoading}
                onResume={handleResumeSession}
              />
            )}

          {!isLoading &&
            activeSession &&
            activeSession.status === "completed_insufficient_sample" && (
              <div className="alert alert-warn" role="status">
                {activeSession.error_message ??
                  "Search completed with fewer postings than the requested target."}
              </div>
            )}

          {!isLoading && activeSession && activeSession.market_brief && (
            <>
              <InsightsDashboard
                brief={activeSession.market_brief}
                threadId={activeSession.thread_id}
                searchAttempts={activeSession.search_attempts}
                executionStatus={activeSession.execution_status}
              />
              <ReportViewer
                threadId={activeSession.thread_id}
                reportMarkdown={activeSession.report_markdown}
                reportJson={activeSession.report_json}
              />
            </>
          )}
        </main>
      </div>
    </div>
  );
}

export default App;
