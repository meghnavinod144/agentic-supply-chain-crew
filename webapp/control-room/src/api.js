// Every call the screen makes to the web server lives here.

async function request(path, options = {}) {
  const response = await fetch(path, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  })
  const body = await response.json().catch(() => ({}))
  if (!response.ok) {
    const problem = new Error(body.detail || `The server replied with ${response.status}.`)
    problem.status = response.status
    if (response.status === 401) window.dispatchEvent(new Event('signed-out'))
    throw problem
  }
  return body
}

export const api = {
  config: () => request('/api/config'),
  me: () => request('/api/me'),
  login: (email, password) =>
    request('/api/login', { method: 'POST', body: JSON.stringify({ email, password }) }),
  signup: (name, email, password) =>
    request('/api/signup', { method: 'POST', body: JSON.stringify({ name, email, password }) }),
  logout: () => request('/api/logout', { method: 'POST' }),
  overview: () => request('/api/overview'),
  factory: () => request('/api/factory'),
  agents: () => request('/api/agents'),
  chat: (member, body) =>
    request(`/api/agents/${encodeURIComponent(member)}/chat`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  audit: () => request('/api/audit'),
  startRun: (mode) => request('/api/runs', { method: 'POST', body: JSON.stringify({ mode }) }),
  run: (runId) => request(`/api/runs/${encodeURIComponent(runId)}`),
  decide: (runId, decision) =>
    request(`/api/runs/${encodeURIComponent(runId)}/decision`, {
      method: 'POST',
      body: JSON.stringify(decision),
    }),
  monitor: (disruptionId, date) =>
    request(`/api/disruptions/${encodeURIComponent(disruptionId)}/monitor`, {
      method: 'POST',
      body: JSON.stringify({ date }),
    }),
  reset: () => request('/api/reset', { method: 'POST' }),
}

// Browser storage can be switched off, so every use is allowed to fail quietly.
export const remember = {
  get(key) {
    try {
      return window.localStorage.getItem(key)
    } catch {
      return null
    }
  },
  set(key, value) {
    try {
      if (value) window.localStorage.setItem(key, value)
      else window.localStorage.removeItem(key)
    } catch {
      // Nothing to do: the screen still works, it just won't remember.
    }
  },
}
