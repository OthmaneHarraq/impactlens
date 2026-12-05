import { useState } from 'react'

// Rough token estimate: about 4 characters per token for English text.
const estimateTokens = (text) => Math.ceil(text.length / 4)

export default function RequestBox({ disabled, onSubmit, hint, title = 'Ask a question' }) {
  const [question, setQuestion] = useState('')
  const canSubmit = !disabled && question.trim().length > 0

  // The box is cleared only when the request succeeds, so a failed request can be retried.
  async function submit(e) {
    e.preventDefault()
    if (!canSubmit) return
    if (await onSubmit(question.trim())) setQuestion('')
  }

  return (
    <form className="panel request-box" onSubmit={submit} data-testid="request-box">
      <h2>{title}</h2>
      <textarea
        data-testid="question"
        rows={5}
        value={question}
        onChange={(e) => setQuestion(e.target.value)}
        onKeyDown={(e) => { if (e.key === 'Enter' && e.ctrlKey) submit(e) }}
        placeholder="e.g. Write a one-page impact report for our funders about this year's tutoring program."
      />
      <div className="request-footer">
        <span className="counter">
          {question.length.toLocaleString()} characters · ~{estimateTokens(question).toLocaleString()} tokens
        </span>
        {hint && <span className="hint">{hint}</span>}
        <button type="submit" className="primary" disabled={!canSubmit} data-testid="submit">Analyze</button>
      </div>
    </form>
  )
}
