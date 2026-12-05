import { useEffect, useState } from 'react'
import { api } from '../api.js'

const EMPTY = {
  name: '', mission: '', programs: [], metrics: [],
  audience: '', tone: 'plain', length: 'medium',
}

// Lists are edited as one item per line in a textarea.
const toLines = (list) => (list ?? []).join('\n')
const fromLines = (text) => text.split('\n').map((s) => s.trim()).filter(Boolean)

export default function ProfilePanel({ profiles, selected, onSelect, onChanged }) {
  const [form, setForm] = useState(EMPTY)
  const [isNew, setIsNew] = useState(!selected)
  const [message, setMessage] = useState(null)

  // Load the selected profile into the form.
  useEffect(() => {
    if (selected) {
      setForm({ ...selected, programs: toLines(selected.programs), metrics: toLines(selected.metrics) })
      setIsNew(false)
    } else {
      setForm({ ...EMPTY, programs: '', metrics: '' })
      setIsNew(true)
    }
  }, [selected?.id])

  const update = (field) => (e) => setForm({ ...form, [field]: e.target.value })

  async function save(e) {
    e.preventDefault()
    const payload = { ...form, programs: fromLines(form.programs), metrics: fromLines(form.metrics) }
    try {
      const saved = isNew ? await api.createProfile(payload) : await api.updateProfile(selected.id, payload)
      await onChanged(saved.id)
      setMessage('Saved ✓')
    } catch (err) {
      setMessage(`Could not save: ${err.message}`)
    }
  }

  async function remove() {
    if (!selected || !window.confirm(`Delete profile "${selected.name}"?`)) return
    await api.deleteProfile(selected.id)
    await onChanged(null)
  }

  function startNew() {
    onSelect(null)
    setForm({ ...EMPTY, programs: '', metrics: '' })
    setIsNew(true)
    setMessage(null)
  }

  return (
    <form className="panel profile-panel" onSubmit={save}>
      <div className="panel-title">
        <h2>Organization profile</h2>
        <button type="button" className="link-button" onClick={startNew} data-testid="profile-new">+ New</button>
      </div>

      {profiles.length > 1 && (
        <label>
          Active profile
          <select data-testid="profile-select" value={selected?.id ?? ''} onChange={(e) => { setMessage(null); onSelect(Number(e.target.value)) }}>
            {isNew && <option value="">(new profile)</option>}
            {profiles.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </label>
      )}

      <label>
        Organization name
        <input required data-testid="profile-name" value={form.name} onChange={update('name')} placeholder="Bright Futures Tutoring" />
      </label>
      <label>
        Mission
        <textarea rows={3} data-testid="profile-mission" value={form.mission} onChange={update('mission')}
                  placeholder="What the organization exists to do" />
      </label>
      <label>
        <span>Programs <small>(one per line)</small></span>
        <textarea rows={3} data-testid="profile-programs" value={form.programs} onChange={update('programs')} />
      </label>
      <label>
        <span>Key metrics tracked <small>(one per line)</small></span>
        <textarea rows={3} data-testid="profile-metrics" value={form.metrics} onChange={update('metrics')} />
      </label>
      <label>
        Report audience
        <input list="audiences" data-testid="profile-audience" value={form.audience} onChange={update('audience')} placeholder="e.g. funders" />
        <datalist id="audiences">
          <option value="Board" /><option value="Funders" /><option value="Staff" /><option value="Community" />
        </datalist>
      </label>
      <div className="row">
        <label>
          Tone
          <select data-testid="profile-tone" value={form.tone} onChange={update('tone')}>
            <option value="formal">Formal</option>
            <option value="plain">Plain</option>
            <option value="persuasive">Persuasive</option>
          </select>
        </label>
        <label>
          Length
          <select data-testid="profile-length" value={form.length} onChange={update('length')}>
            <option value="short">Short</option>
            <option value="medium">Medium</option>
            <option value="detailed">Detailed</option>
          </select>
        </label>
      </div>

      <div className="row actions">
        <button type="submit" className="primary" data-testid="profile-save">{isNew ? 'Create profile' : 'Save changes'}</button>
        {!isNew && <button type="button" className="danger" onClick={remove}>Delete</button>}
      </div>
      {message && <p className="form-message" data-testid="profile-message">{message}</p>}
    </form>
  )
}
