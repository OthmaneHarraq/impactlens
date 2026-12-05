import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

// Renders the model's markdown answer (headings, lists, tables) instead of raw text.
export default function AnswerView({ result }) {
  return (
    <article className="panel report">
      <ReactMarkdown remarkPlugins={[remarkGfm]}>{result.answer}</ReactMarkdown>
      <p className="meta">LLM calls used: {result.llm_calls}</p>
    </article>
  )
}
