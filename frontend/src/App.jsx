import { useEffect, useRef, useState } from 'react'
import { api, pollJob } from './api.js'
import ProfilePanel from './components/ProfilePanel.jsx'
import SavedSessions from './components/SavedSessions.jsx'
import DataPanel from './components/DataPanel.jsx'
import RequestBox from './components/RequestBox.jsx'
import StatusBanner from './components/StatusBanner.jsx'
import ReportView from './components/ReportView.jsx'

const LAST_PROFILE_KEY = 'impactlens.lastProfileId'

export default function App() {
  const [health, setHealth] = useState(null)
  const [profiles, setProfiles] = useState([])
  const [selectedId, setSelectedId] = useState(null)
  const [session, setSession] = useState(null)        // {id, saved, ...}
  const [savedSessions, setSavedSessions] = useState([])
  const [dataset, setDataset] = useState(null)        // {dataset_name, stripped_columns, preview}
  const [versions, setVersions] = useState([])        // v1, v2, ... for this session
  const [selectedVersion, setSelectedVersion] = useState(null)
  const [job, setJob] = useState(null)                // latest job snapshot while running
  const [error, setError] = useState(null)
  const sessionRef = useRef(null)

  const busy = job?.state === 'running'
  const selectedProfile = profiles.find((p) => p.id === selectedId) ?? null
  const latest = versions[versions.length - 1]

  // On first load: check backend config and auto-load the last used profile.
  useEffect(() => {
    api.health().then(setHealth).catch(() => setHealth({ ok: false, problems: ['Backend is not running on port 8000.'] }))
    refreshProfiles(Number(localStorage.getItem(LAST_PROFILE_KEY)) || null)
  }, [])

  // Each active profile starts with a fresh session.
  useEffect(() => {
    if (!selectedId) return
    let cancelled = false
    api.createSession(selectedId).then((s) => {
      if (cancelled) { api.endSession(s.id); return }
      showSession(s)
    })
    refreshSaved(selectedId)
    return () => { cancelled = true }
  }, [selectedId])

  // Privacy: when the tab closes, an unsaved session (data, charts, versions) is deleted.
  useEffect(() => {
    const onUnload = () => {
      const s = sessionRef.current
      if (s && !s.saved) api.endSessionOnUnload(s.id)
    }
    window.addEventListener('pagehide', onUnload)
    return () => window.removeEventListener('pagehide', onUnload)
  }, [])

  // Switch to another session; the previous one is deleted unless it was saved.
  function showSession(next, { dataset: nextDataset = null, versions: nextVersions = [] } = {}) {
    const old = sessionRef.current
    if (old && !old.saved && old.id !== next?.id) api.endSession(old.id).catch(() => {})
    sessionRef.current = next
    setSession(next)
    setDataset(nextDataset)
    setVersions(nextVersions)
    setSelectedVersion(nextVersions.length ? nextVersions[nextVersions.length - 1].number : null)
    setError(null)
  }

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

  async function refreshSaved(profileId) {
    try { setSavedSessions(await api.listSavedSessions(profileId)) } catch { setSavedSessions([]) }
  }

  function selectProfile(id) {
    setSelectedId(id)
    if (id) localStorage.setItem(LAST_PROFILE_KEY, String(id))
  }

  function handleUploaded(upload) {
    setDataset(upload)
    setVersions([]) // a new dataset starts a new thread
    setSelectedVersion(null)
  }

  async function handleAsk(question) {
    setError(null)
    try {
      const { job_id } = await api.ask(session.id, question)
      const finished = await pollJob(job_id, setJob)
      api.health().then(setHealth).catch(() => {}) // the active model may have changed (daily-limit fallback)
      if (finished.state === 'done') {
        setVersions((v) => [...v, finished.result])
        setSelectedVersion(finished.result.number)
        return true
      }
      setError(finished.error)
    } catch (err) {
      setError(err.message)
    }
    return false
  }

  async function handleRollback(number) {
    if (!window.confirm(`Roll back to v${number}? Newer versions will be removed.`)) return
    const res = await api.rollback(session.id, number)
    setVersions(res.versions)
    setSelectedVersion(number)
  }

  async function handleSave() {
    const saved = await api.saveSession(session.id)
    sessionRef.current = saved
    setSession(saved)
    refreshSaved(selectedId)
  }

  async function handleEnd() {
    const current = sessionRef.current
    if (current && !current.saved) await api.endSession(current.id)
    sessionRef.current = null
    showSession(await api.createSession(selectedId))
  }

  async function openSaved(id) {
    const s = await api.getSession(id)
    showSession(s, {
      dataset: s.preview ? { dataset_name: s.dataset_name, stripped_columns: s.stripped_columns, preview: s.preview } : null,
      versions: s.versions,
    })
  }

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
          <SavedSessions sessions={savedSessions} currentId={session?.id} onOpen={openSaved} />
        </aside>

        <main className="main">
          <DataPanel sessionId={session?.id} dataset={dataset} onUploaded={handleUploaded}
                     disabled={!session || busy} hasVersions={versions.length > 0} />
          {latest && (
            <ReportView versions={versions} selected={selectedVersion} onSelect={setSelectedVersion}
                        onRollback={handleRollback} session={session} onSave={handleSave} onEnd={handleEnd} />
          )}
          {busy && <StatusBanner job={job} />}
          {error && <div className="error-box" data-testid="error">{error}</div>}
          <RequestBox
            disabled={busy || !dataset}
            onSubmit={handleAsk}
            title={latest ? `Ask a follow-up (refines v${latest.number})` : 'Ask a question'}
            placeholder={latest
              ? 'e.g. Make it shorter, focus on one group, or add a chart comparing sites.'
              : 'e.g. Write an impact report for our funder.'}
            hint={!selectedProfile ? 'Save an organization profile first.' : !dataset ? 'Upload a dataset first.' : null}
          />
        </main>
      </div>
    </div>
  )
}
