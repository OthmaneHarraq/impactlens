import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { CodePanel, GuidancePanel, TracePanel } from './Panels.jsx'

// The report screen: version tabs, the rendered report, warnings, and transparency panels.
export default function ReportView({ versions, selected, onSelect, onRollback, session, onSave, onEnd }) {
  const version = versions.find((v) => v.number === selected) ?? versions[versions.length - 1]
  const latest = versions[versions.length - 1]
  const isLatest = version.number === latest.number
  const r = version.result

  return (
    <section className="panel thread" data-testid="thread">
      <div className="thread-bar">
        <div className="version-tabs" role="tablist">
          {versions.map((v) => (
            <button key={v.number} role="tab" data-testid="version-tab"
                    className={`version-tab ${v.number === version.number ? 'active' : ''}`}
                    aria-selected={v.number === version.number} onClick={() => onSelect(v.number)}
                    title={v.question}>
              v{v.number}{v.number === 1 ? ' · initial' : ' · refinement'}
            </button>
          ))}
        </div>
        <div className="session-actions">
          {session?.saved
            ? <span className="pill" data-testid="saved-pill">Session saved</span>
            : <button type="button" onClick={onSave} data-testid="save-session">Save session</button>}
          <button type="button" onClick={onEnd} data-testid="end-session">End session</button>
        </div>
      </div>

      <article className="report" data-testid="report">
        <header className="report-header">
          <div>
            <span className={`kind-badge ${r.request_type}`}>{r.request_type === 'report' ? 'Report' : 'Answer'}</span>
            <span className="question-label">v{version.number}: “{version.question}”</span>
          </div>
          <span className="meta-inline">
            {r.models_used?.join(', ')} · {r.llm_calls} LLM calls · {r.code_runs.length} code runs ·{' '}
            {r.charts.length} chart{r.charts.length === 1 ? '' : 's'} · {r.seconds}s
          </span>
        </header>

        {!isLatest && (
          <div className="notice info older-notice">
            You are viewing an older version (v{version.number}). Follow-ups build on the latest version (v{latest.number}).
            <button type="button" onClick={() => onRollback(version.number)} data-testid="rollback">
              Roll back to v{version.number}
            </button>
          </div>
        )}
        {r.flagged_numbers?.length > 0 && (
          <div className="notice warn" data-testid="flagged-numbers">
            <strong>Check these numbers:</strong> {r.flagged_numbers.join(', ')}. They don't match any output
            from the executed code (allowing for rounding), so verify them before sharing.
          </div>
        )}
        {r.verify_issues?.length > 0 && (
          <div className="notice warn">
            <strong>Verification issues the agent could not fix:</strong> {r.verify_issues.join(' ')}
          </div>
        )}

        <div className="markdown">
          <ReactMarkdown remarkPlugins={[remarkGfm]}>{r.report}</ReactMarkdown>
        </div>

        <p className="ai-notice" data-testid="ai-notice">
          AI-generated analysis. Check the Code used panel and the limitations before sharing. Not a substitute
          for a professional evaluator, especially for claims that the program caused an outcome.
          {r.flagged_numbers?.length > 0 && (
            <span data-testid="ai-notice-flagged"> Some numbers could not be verified against code output.</span>
          )}
        </p>
      </article>

      {/* key: switching versions remounts the panels, so they start collapsed */}
      <div className="panels" key={version.number} data-testid="panels">
        <CodePanel runs={r.code_runs} />
        <GuidancePanel chunks={r.guidance} />
        <TracePanel trace={r.trace} retries={r.retries} promptLog={r.prompt_log} />
      </div>
    </section>
  )
}
