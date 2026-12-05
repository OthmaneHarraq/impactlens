import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

// Renders the model's markdown answer (headings, lists, tables, embedded chart images).
export default function AnswerView({ version }) {
  const result = version.result
  return (
    <article className="panel report" data-testid="report">
      <p className="question-label">v{version.number} · “{version.question}”</p>
      <ReactMarkdown remarkPlugins={[remarkGfm]}>{result.report}</ReactMarkdown>
      <p className="meta">
        LLM calls used: {result.llm_calls} · code runs: {result.code_runs.length} · charts: {result.charts.length}
      </p>
    </article>
  )
}
