import { useEffect, useRef, useState } from 'react'
import { api, pollJob } from './api.js'
import ProfilePanel from './components/ProfilePanel.jsx'
import DataPanel from './components/DataPanel.jsx'
import RequestBox from './components/RequestBox.jsx'
import StatusBanner from './components/StatusBanner.jsx'
import AnswerView from './components/AnswerView.jsx'

const LAST_PROFILE_KEY = 'impactlens.lastProfileId'

export default function App() {
  const [health, setHealth] = useState(null)
  const [profiles, setProfiles] = useState([])
  const [selectedId, setSelectedId] = useState(null)
  const [session, setSession] = useState(null) // {id, saved, ...}
  const [dataset, setDataset] = useState(null) // upload response: preview, stripped columns
  const [versions, setVersions] = useState([])
  const [job, setJob] = useState(null) // latest job snapshot while running
  const [error, setError] = useState(null)
  const sessionRef = useRef(null)

  const busy = job?.state === 'running'
  const selectedProfile = profiles.find((p) => p.id === selectedId) ?? null

  // On first load: check backend config and auto-load the last used profile.
  useEffect(() => {
    api.health().then(setHealth).catch(() => setHealth({ ok: false, problems: ['Backend is not running on port 8000.'] }))
    refreshProfiles(Number(localStorage.getItem(LAST_PROFILE_KEY)) || null)
  }, [])

  // Each active profile gets a fresh session. Unsaved sessions are deleted when replaced or when the tab closes.
  useEffect(() => {
    if (!selectedId) return
    let cancelled = false
    api.createSession(selectedId).then((s) => {
      if (cancelled) { api.endSession(s.id); return }
      sessionRef.current = s
      setSession(s); setDataset(null); setVersions([]); setError(null)
    })
    return () => {
      cancelled = true
      const old = sessionRef.current
      if (old && !old.saved) api.endSession(old.id).catch(() => {})
      sessionRef.current = null
    }
  }, [selectedId])

  useEffect(() => {
    const onUnload = () => {
      const s = sessionRef.current
      if (s && !s.saved) api.endSessionOnUnload(s.id)
    }
    window.addEventListener('pagehide', onUnload)
    return () => window.removeEventListener('pagehide', onUnload)
  }, [])

  async function refreshProfiles(preferId) {
    try {
      const list = await api.listProfiles()
      setProfiles(list)
      const keep = list.find((p) => p.id === preferId) ?? list[0] ?? null
      selectProfile(keep?.id ?? null)
    } catch {
      setError('Could not load profiles. Is the backend running? (npm run dev:backend)')
    }
  }

  function selectProfile(id) {
    setSelectedId(id)
    if (id) localStorage.setItem(LAST_PROFILE_KEY, String(id))
  }

  function handleUploaded(upload) {
    setDataset(upload)
    setVersions([]) // a new dataset starts a new thread
  }

  async function handleAsk(question) {
    setError(null)
    try {
      const { job_id } = await api.ask(session.id, question)
      const finished = await pollJob(job_id, setJob)
      if (finished.state === 'done') {
        setVersions((v) => [...v, finished.result])
        return true
      }
      setError(finished.error)
    } catch (err) {
      setError(err.message)
    }
    return false
  }

  const latest = versions[versions.length - 1]

  return (
    <div className="app">
      <header className="app-header">
        <h1>ImpactLens</h1>
        <span className="tagline">AI data analyst for small nonprofits</span>
        {health && (
          <span className={`health ${health.ok ? 'ok' : 'bad'}`}>
            {health.ok ? `Model: ${health.model}` : health.problems.join(' · ')}
          </span>
        )}
      </header>

      <div className="layout">
        <aside className="sidebar">
          <ProfilePanel profiles={profiles} selected={selectedProfile} onSelect={selectProfile}
                        onChanged={refreshProfiles} />
        </aside>

        <main className="main">
          <DataPanel sessionId={session?.id} dataset={dataset} onUploaded={handleUploaded}
                     disabled={!session || busy} />
          {latest && <AnswerView version={latest} />}
          {busy && <StatusBanner job={job} />}
          {error && <div className="error-box" data-testid="error">{error}</div>}
          <RequestBox
            disabled={busy || !dataset}
            onSubmit={handleAsk}
            title={latest ? 'Ask a follow-up' : 'Ask a question'}
            hint={!selectedProfile ? 'Save an organization profile first.' : !dataset ? 'Upload a dataset first.' : null}
          />
        </main>
      </div>
    </div>
  )
}
