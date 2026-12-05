import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

// Collapsible transparency panels: what code ran, what guidance was retrieved, and every agent step.

function Panel({ testId, title, count, children }) {
  return (
    <details className="collapsible" data-testid={testId}>
      <summary>
        <span>{title}</span>
        <span className="count">{count}</span>
      </summary>
      <div className="collapsible-body">{children}</div>
    </details>
  )
}

export function CodePanel({ runs }) {
  return (
    <Panel testId="panel-code" title="Code used" count={`${runs.length} run${runs.length === 1 ? '' : 's'}`}>
      {runs.length === 0 && <p className="muted">No code was run for this version.</p>}
      {runs.map((run, i) => (
        <div key={i} className="code-run">
          <div className="code-run-head">
            <span className="tool-name">{run.tool}</span>
            <span className={`status ${run.ok ? 'ok' : 'fail'}`}>{run.ok ? 'succeeded' : 'failed'}</span>
            <span className="muted">run {i + 1}</span>
          </div>
          <pre className="code"><code>{run.code}</code></pre>
          {run.output && (<><div className="label">Output</div><pre className="output">{run.output}</pre></>)}
          {run.error && (<><div className="label">Error</div><pre className="output error">{run.error}</pre></>)}
        </div>
      ))}
    </Panel>
  )
}

export function GuidancePanel({ chunks }) {
  return (
    <Panel testId="panel-guidance" title="Guidance used" count={`${chunks.length} passage${chunks.length === 1 ? '' : 's'}`}>
      {chunks.length === 0 && <p className="muted">No guidance was retrieved.</p>}
      {chunks.map((c, i) => (
        <div key={i} className="guidance-chunk">
          <div className="guidance-head">
            <span className="source">{c.source}</span>
            <span className="muted">{c.title}</span>
            <span className="score" title="cosine similarity">relevance {c.score.toFixed(2)}</span>
          </div>
          <blockquote><ReactMarkdown remarkPlugins={[remarkGfm]}>{c.text}</ReactMarkdown></blockquote>
          {c.query && <div className="muted small">Retrieved for: “{c.query}”</div>}
        </div>
      ))}
    </Panel>
  )
}

const shorten = (text, n = 160) => (text.length > n ? `${text.slice(0, n)}…` : text)

function formatArgs(args) {
  const entries = Object.entries(args ?? {})
  if (entries.length === 0) return '—'
  return entries.map(([k, v]) => `${k}: ${shorten(String(v).replace(/\s+/g, ' '), 140)}`).join('\n')
}

export function TracePanel({ trace, retries, promptLog }) {
  return (
    <Panel testId="panel-trace" title="Agent trace" count={`${trace.length} steps · ${retries} retr${retries === 1 ? 'y' : 'ies'}`}>
      <table className="trace-table">
        <thead>
          <tr><th>#</th><th>Stage</th><th>Tool / step</th><th>Arguments</th><th>Result</th><th>Time</th></tr>
        </thead>
        <tbody>
          {trace.map((t) => (
            <tr key={t.order} className={t.ok ? '' : 'not-ok'}>
              <td>{t.order}</td>
              <td><span className={`stage stage-${t.step}`}>{t.step}</span></td>
              <td className="tool-name">{t.tool}</td>
              <td><pre className="args">{formatArgs(t.args)}</pre></td>
              <td><pre className="args">{shorten(t.result_summary.replace(/<\/?data>/g, '').trim(), 260)}</pre></td>
              <td className="muted">{t.seconds}s</td>
            </tr>
          ))}
        </tbody>
      </table>
      {promptLog && <p className="muted small">Full prompts for this run: docs/prompt_logs/{promptLog}</p>}
    </Panel>
  )
}
