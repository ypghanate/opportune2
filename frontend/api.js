// Talks to the FastAPI backend (api.py). Set VITE_API_URL in .env if it isn't on :8000.
const BASE = import.meta.env.VITE_API_URL || "http://localhost:8000";
const KEY = "opportune_token";

// The sign-in lasts for one visit: it lives in sessionStorage, so closing the tab or window signs you out. Your browser or
// password manager can still fill in the saved email and password. Any older long-lived sign-in is cleared.
try { localStorage.removeItem(KEY); } catch { /* storage unavailable */ }
export const getToken = () => {
  try { return sessionStorage.getItem(KEY); } catch { return null; }
};
export const setToken = (t) => {
  try { recent.clear(); } catch { /* not ready yet */ }
  try { t ? sessionStorage.setItem(KEY, t) : sessionStorage.removeItem(KEY); } catch { /* storage unavailable */ }
};

// The first time you run the agent in a visit starts the clock for the suggestion pop-ups (checkin.jsx).
// Kept in memory only, so reloading the page starts a fresh visit: no suggestions until you run the agent again.
let ranAt = 0;
export const getRanAt = () => ranAt;
export const markAgentRun = () => {
  if (!ranAt) ranAt = Date.now();
  window.dispatchEvent(new Event("opportune:agent-run"));
};

let onAuthError = () => {};
export const setAuthErrorHandler = (fn) => { onAuthError = fn; };

export class ApiError extends Error {
  constructor(message, status) { super(message); this.status = status; }
}

// Speed: the page header and the page itself ask for the same few lists (profile, opportunities, applications, plan) at the same moment.
// Identical GETs already in flight share one request, and a handful of read-only lists are remembered for a few seconds.
// Any change (POST, PUT, DELETE) forgets everything, so what you see is never older than your last action.
const inflight = new Map();
const recent = new Map();
const CACHE_MS = { "/api/profile": 5000, "/api/opportunities": 5000, "/api/applications": 5000, "/api/billing": 30000, "/api/meta": 600000 };
const sameUser = () => getToken() || "";

async function request(path, opts = {}) {
  const method = opts.method || "GET";
  if (method !== "GET") {
    recent.clear();
    return send(path, opts);
  }
  const key = sameUser() + " " + path;
  const ttl = CACHE_MS[path];
  const hit = ttl && recent.get(key);
  if (hit && Date.now() - hit.at < ttl) return hit.data;
  if (inflight.has(key)) return inflight.get(key);
  const p = send(path, opts)
    .then((data) => { if (ttl) recent.set(key, { at: Date.now(), data }); return data; })
    .finally(() => inflight.delete(key));
  inflight.set(key, p);
  return p;
}

async function send(path, { method = "GET", json, form } = {}) {
  const headers = {};
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  if (json !== undefined) headers["Content-Type"] = "application/json";

  let res;
  try {
    res = await fetch(BASE + path, {
      method,
      headers,
      body: form ?? (json !== undefined ? JSON.stringify(json) : undefined),
    });
  } catch {
    throw new ApiError(`Can't reach the server at ${BASE}. Check that the API is running.`, 0);
  }

  let data = null;
  try { data = await res.json(); } catch { /* empty body */ }

  if (!res.ok) {
    if (res.status === 401 || (res.status === 403 && data?.detail === "Not authenticated")) {
      setToken(null);
      onAuthError();
    }
    const d = data?.detail;
    const message = typeof d === "string" ? d : Array.isArray(d) ? d.map((e) => String(e.msg).replace(/^Value error, /, "")).join(" ") : "Something went wrong. Try again.";
    throw new ApiError(message, res.status);
  }
  return data;
}

// Lets the dashboard header refresh its counts.
const changed = (r) => {
  window.dispatchEvent(new Event("opps-changed"));
  return r;
};

export const api = {
  meta: () => request("/api/meta"),
  register: (email, password, extra = {}) => request("/api/auth/register", { method: "POST", json: { email, password, ...extra } }),
  forgotPassword: (email) => request("/api/auth/forgot", { method: "POST", json: { email } }),
  resetPassword: (token, password) => request("/api/auth/reset", { method: "POST", json: { token, password } }),
  setAgentEnabled: (enabled) => request("/api/agent/enabled", { method: "POST", json: { enabled } }),
  login: (email, password) => request("/api/auth/login", { method: "POST", json: { email, password } }),
  getProfile: () => request("/api/profile"),
  saveProfile: (profile) => request("/api/profile", { method: "PUT", json: profile }),
  uploadCv: (file) => {
    const form = new FormData();
    form.append("file", file);
    return request("/api/profile/cv", { method: "POST", form });
  },
  search: (query, categories) => (markAgentRun(), request)("/api/opportunities/search", { method: "POST", json: { query, categories } }).then(changed),
  progress: (kind) => request(`/api/progress/${kind}`),
  opportunities: () => request("/api/opportunities"),
  deleteAllOpportunities: () => request("/api/opportunities", { method: "DELETE" }).then(changed),
  calendar: (start, end) => request(`/api/calendar?start=${encodeURIComponent(start)}&end=${encodeURIComponent(end)}`),
  googleConnect: () => request("/api/google/connect"),
  googleDisconnect: () => request("/api/google", { method: "DELETE" }),
  checkins: () => request("/api/checkins"),
  checkin: (id, done, note) => request(`/api/blocks/${id}/checkin`, { method: "POST", json: { done, note } }).then(changed),
  agentStatus: () => request("/api/agent/status"),
  agentPulse: () => request("/api/agent/pulse"),
  agentLog: () => request("/api/agent/log"),
  agentQuestions: () => request("/api/agent/questions"),
  answerQuestion: (id, answer = "") => request(`/api/agent/log/${id}/answer`, { method: "POST", json: { answer } }).then(changed),
  skipOpportunity: (id) => request(`/api/opportunities/${id}/skip`, { method: "POST" }).then(changed),
  agentThinking: () => request("/api/agent/thinking"),
  runAgent: () => (markAgentRun(), request)("/api/agent/run", { method: "POST" }).then(changed),
  applications: () => request("/api/applications"),
  importApplication: (body) => request("/api/applications/import", { method: "POST", json: body }).then(changed),
  changeStage: (id, form) => request(`/api/applications/${id}/stage`, { method: "POST", form }).then(changed),
  billing: () => request("/api/billing"),
  checkout: (plan) => request("/api/billing/checkout", { method: "POST", json: { plan } }),
  approve: (ids) => request("/api/opportunities/approve", { method: "POST", json: ids }).then(changed),
};


// Wakes the free server while the visitor is still reading the home page or typing their email, so the first real request is quick.
try { if (typeof window !== "undefined") setTimeout(() => { fetch(BASE + "/api/health").catch(() => {}); }, 0); } catch { /* ignore */ }
