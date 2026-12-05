// Thin wrapper around the FastAPI backend. Vite proxies /api to http://127.0.0.1:8000.

async function request(path, options = {}) {
  const isForm = options.body instanceof FormData
  const res = await fetch(`/api${path}`, {
    headers: isForm ? {} : { 'Content-Type': 'application/json' },
    ...options,
  })
  if (!res.ok) {
    let detail = res.statusText
    try {
      const body = await res.json()
      detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail)
    } catch {
      /* response wasn't JSON */
    }
    throw new Error(detail || `Request failed (${res.status})`)
  }
  return res.json()
}

const post = (path, body) => request(path, { method: 'POST', body: body === undefined ? undefined : JSON.stringify(body) })

export const api = {
  health: () => request('/health'),

  listProfiles: () => request('/profiles'),
  createProfile: (profile) => post('/profiles', profile),
  updateProfile: (id, profile) => request(`/profiles/${id}`, { method: 'PUT', body: JSON.stringify(profile) }),
  deleteProfile: (id) => request(`/profiles/${id}`, { method: 'DELETE' }),

  createSession: (profileId) => post('/sessions', { profile_id: profileId }),
  getSession: (id) => request(`/sessions/${id}`),
  listSavedSessions: (profileId) => request(`/sessions?profile_id=${profileId}`),
  saveSession: (id) => post(`/sessions/${id}/save`),
  endSession: (id) => post(`/sessions/${id}/end`),
  // Used when the tab closes: sendBeacon survives page unload, fetch may not.
  endSessionOnUnload: (id) => navigator.sendBeacon(`/api/sessions/${id}/end`),

  upload: (sessionId, file, stripPii) => {
    const form = new FormData()
    form.append('file', file)
    form.append('strip_pii', stripPii ? 'true' : 'false')
    return request(`/sessions/${sessionId}/upload`, { method: 'POST', body: form })
  },
  ask: (sessionId, question) => post(`/sessions/${sessionId}/ask`, { question }),
  rollback: (sessionId, number) => post(`/sessions/${sessionId}/rollback/${number}`),
  getJob: (jobId) => request(`/jobs/${jobId}`),
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

// Poll a background job until it finishes. onUpdate receives every status snapshot.
// Tolerates a few network hiccups (e.g. the backend reloading) before giving up.
export async function pollJob(jobId, onUpdate) {
  let failures = 0
  while (true) {
    try {
      const job = await api.getJob(jobId)
      failures = 0
      onUpdate(job)
      if (job.state !== 'running') return job
    } catch (err) {
      failures += 1
      if (failures >= 5) throw err
    }
    await sleep(1000)
  }
}
