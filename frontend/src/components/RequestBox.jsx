import { useState } from 'react'

// Rough token estimate: about 4 characters per token for English text.
const estimateTokens = (text) => Math.ceil(text.length / 4)

export default function RequestBox({ disabled, onSubmit, hint }) {
  const [question, setQuestion] = useState('')
  const canSubmit = !disabled && question.trim().length > 0

  function submit(e) {
    e.preventDefault()
    if (canSubmit) onSubmit(question.trim())
  }

  return (
    <form className="panel request-box" onSubmit={submit}>
      <h2>Ask a question</h2>
      <textarea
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
        <button type="submit" className="primary" disabled={!canSubmit}>Analyze</button>
      </div>
    </form>
  )
}
