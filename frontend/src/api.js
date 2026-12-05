// Thin wrapper around the FastAPI backend. Vite proxies /api to http://127.0.0.1:8000.

async function request(path, options = {}) {
  const res = await fetch(`/api${path}`, {
    headers: { 'Content-Type': 'application/json' },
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

export const api = {
  health: () => request('/health'),
  listProfiles: () => request('/profiles'),
  createProfile: (profile) => request('/profiles', { method: 'POST', body: JSON.stringify(profile) }),
  updateProfile: (id, profile) => request(`/profiles/${id}`, { method: 'PUT', body: JSON.stringify(profile) }),
  deleteProfile: (id) => request(`/profiles/${id}`, { method: 'DELETE' }),
  ask: (payload) => request('/ask', { method: 'POST', body: JSON.stringify(payload) }),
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
