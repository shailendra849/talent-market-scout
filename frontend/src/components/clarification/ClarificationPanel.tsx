import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import type {
  ClarificationAnswerItem,
  ClarificationQuestionItem,
} from "../../types/api";

interface ClarificationPanelProps {
  threadId: string;
  questions: ClarificationQuestionItem[];
  isSubmitting: boolean;
  onResume: (answers: ClarificationAnswerItem[]) => Promise<void> | void;
}

export function ClarificationPanel({
  threadId,
  questions,
  isSubmitting,
  onResume,
}: ClarificationPanelProps) {
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [validationErrors, setValidationErrors] = useState<Record<string, string>>({});

  useEffect(() => {
    const initial: Record<string, string> = {};
    for (const q of questions) {
      initial[q.id] = "";
    }
    setAnswers(initial);
    setValidationErrors({});
  }, [threadId, questions]);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (isSubmitting) return;

    const nextErrors: Record<string, string> = {};
    for (const q of questions) {
      if (!(answers[q.id] ?? "").trim()) {
        nextErrors[q.id] = "Please provide an answer before resuming.";
      }
    }
    setValidationErrors(nextErrors);
    if (Object.keys(nextErrors).length > 0) {
      return;
    }

    const payload: ClarificationAnswerItem[] = questions.map((q) => ({
      id: q.id,
      answer: (answers[q.id] ?? "").trim(),
    }));
    await onResume(payload);
  };

  return (
    <section className="panel" aria-label="Clarification Required">
      <div className="panel-header">
        <h2 className="panel-title">Clarification Required</h2>
        <span className="thread-code">thread: {threadId}</span>
      </div>
      <div className="alert alert-info" style={{ marginBottom: 14 }}>
        The LangGraph agent paused via <code>interrupt()</code> and is waiting for your input to
        resume the same session checkpoint.
      </div>
      <form onSubmit={handleSubmit} noValidate>
        <div className="clarification-list">
          {questions.map((item, idx) => (
            <div key={item.id} className="clarification-card">
              <div className="field-group">
                <label className="field-label" htmlFor={`clarify-${item.id}`}>
                  Question {idx + 1} — {item.label}
                  <span className="required-mark">*</span>
                </label>
                <p style={{ margin: "2px 0 6px", fontWeight: 500 }}>{item.question}</p>
                <input
                  id={`clarify-${item.id}`}
                  type="text"
                  className="field-input"
                  placeholder={
                    item.current_value
                      ? `Current value: ${item.current_value}`
                      : "Enter your clarification..."
                  }
                  value={answers[item.id] ?? ""}
                  onChange={(e) =>
                    setAnswers((prev) => ({ ...prev, [item.id]: e.target.value }))
                  }
                  disabled={isSubmitting}
                />
                {validationErrors[item.id] && (
                  <span className="field-error">{validationErrors[item.id]}</span>
                )}
              </div>
            </div>
          ))}
        </div>

        <div className="form-actions">
          <span className="muted-note">
            Resuming executes <code>Command(resume=...)</code> on the same thread.
          </span>
          <button type="submit" className="btn btn-primary" disabled={isSubmitting}>
            {isSubmitting ? "Resuming Session..." : "Submit Answers & Resume"}
          </button>
        </div>
      </form>
    </section>
  );
}
