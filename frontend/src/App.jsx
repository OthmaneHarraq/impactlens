import { useEffect, useState } from 'react'
import { api, pollJob } from './api.js'
import ProfilePanel from './components/ProfilePanel.jsx'
import RequestBox from './components/RequestBox.jsx'
import StatusBanner from './components/StatusBanner.jsx'
import AnswerView from './components/AnswerView.jsx'

const LAST_PROFILE_KEY = 'impactlens.lastProfileId'

export default function App() {
  const [health, setHealth] = useState(null)
  const [profiles, setProfiles] = useState([])
  const [selectedId, setSelectedId] = useState(null)
  const [job, setJob] = useState(null) // latest job snapshot while running
  const [answer, setAnswer] = useState(null)
  const [error, setError] = useState(null)

  const busy = job?.state === 'running'

  // On first load: check backend config and auto-load the last used profile.
  useEffect(() => {
    api.health().then(setHealth).catch(() => setHealth({ ok: false, problems: ['Backend is not running on port 8000.'] }))
    refreshProfiles(Number(localStorage.getItem(LAST_PROFILE_KEY)) || null)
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

  async function handleAsk(question) {
    setError(null)
    setAnswer(null)
    try {
      const { job_id } = await api.ask({ profile_id: selectedId, question })
      const finished = await pollJob(job_id, setJob)
      if (finished.state === 'done') setAnswer(finished.result)
      else setError(finished.error)
    } catch (err) {
      setError(err.message)
    } finally {
      setJob((j) => (j?.state === 'running' ? null : j))
    }
  }

  const selectedProfile = profiles.find((p) => p.id === selectedId) ?? null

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
          <ProfilePanel
            profiles={profiles}
            selected={selectedProfile}
            onSelect={selectProfile}
            onChanged={refreshProfiles}
          />
        </aside>

        <main className="main">
          <RequestBox disabled={busy || !selectedProfile} onSubmit={handleAsk}
                      hint={!selectedProfile ? 'Save an organization profile first.' : null} />
          {busy && <StatusBanner job={job} />}
          {error && <div className="error-box">{error}</div>}
          {answer && <AnswerView result={answer} />}
        </main>
      </div>
    </div>
  )
}
