// Saved sessions for the active profile. Unsaved sessions are deleted when they end, so they never appear here.
export default function SavedSessions({ sessions, currentId, onOpen }) {
  if (!sessions.length) return null
  return (
    <section className="panel saved-sessions" data-testid="saved-sessions">
      <h2>Saved sessions</h2>
      <ul>
        {sessions.map((s) => (
          <li key={s.id}>
            <button type="button" className={`link-button ${s.id === currentId ? 'current' : ''}`}
                    onClick={() => onOpen(s.id)} disabled={s.id === currentId}>
              {s.dataset_name ?? 'No dataset'}
              {s.id === currentId && <span className="open-tag">(open)</span>}
            </button>
            <span className="muted small">{new Date(s.created_at).toLocaleString()}</span>
          </li>
        ))}
      </ul>
    </section>
  )
}
