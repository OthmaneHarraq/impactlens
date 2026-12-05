// Live progress for a running job. Rate-limit waits are highlighted, not treated as errors.
export default function StatusBanner({ job }) {
  const message = job?.status_message ?? 'Working...'
  const rateLimited = /rate limit|pacing|busy|retrying/i.test(message)
  return (
    <div className={`status-banner ${rateLimited ? 'waiting' : ''}`}>
      <span className="spinner" aria-hidden="true" />
      <span>{message}</span>
    </div>
  )
}
