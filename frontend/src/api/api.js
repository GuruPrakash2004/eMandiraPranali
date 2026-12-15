// The ONLY place in the frontend that knows the backend's URL.
// Every feature imports an endpoint module (see src/api/endpoints/*.js),
// never axios directly — see /CLAUDE.md §5.
import axios from 'axios'

// Unset = same origin: the backend serves this site and the API under /api/v1, so a deployed build needs no config.
// (`npm run dev` proxies /api to the backend, see vite.config.js.) Set VITE_API_BASE_URL only to point at another server.
// When both the page and the configured API are on this machine, the API host follows the address the page was opened
// at: a build made with VITE_API_BASE_URL=http://localhost:8010 still works when opened as http://127.0.0.1:8010
// (otherwise the login cookie belongs to another host and every request is "not signed in").
function resolveBaseUrl() {
  const configured = import.meta.env.VITE_API_BASE_URL
  if (!configured) return '/api/v1'
  try {
    const u = new URL(configured)
    const loopback = (h) => ['localhost', '127.0.0.1', '[::1]', '::1'].includes(h)
    if (typeof window !== 'undefined' && loopback(u.hostname) && loopback(window.location.hostname)) u.hostname = window.location.hostname
    return u.toString().replace(/\/$/, '')
  } catch {
    return configured
  }
}
const BASE_URL = resolveBaseUrl()

/** Absolute URL for a backend path, for tags that cannot go through axios (e.g. <video src>). */
export const apiUrl = (path) => `${BASE_URL || ''}${path}`

export const api = axios.create({
  baseURL: BASE_URL,
  withCredentials: true, // the login session is an HttpOnly cookie set by the backend
})

const SIGNED_IN_KEY = 'vtemple_signed_in' // UI hint only; the real session is the HttpOnly cookie
const FY_KEY = 'vtemple_fy_id'
const FY_LABEL_KEY = 'vtemple_fy_label'

export function isSignedIn() {
  return localStorage.getItem(SIGNED_IN_KEY) === '1'
}
export function setSession({ financial_year_id, financial_year_label }) {
  localStorage.setItem(SIGNED_IN_KEY, '1')
  if (financial_year_id) localStorage.setItem(FY_KEY, String(financial_year_id))
  if (financial_year_label) localStorage.setItem(FY_LABEL_KEY, financial_year_label)
}
/** "DD-MMM-YYYY - DD-MMM-YYYY" of the year this session works in (from sign-in), or ''. */
export function getFyLabel() {
  return localStorage.getItem(FY_LABEL_KEY) || ''
}
/** "FY 2026-27" of the year this session works in, or ''. */
export function getFyShort() {
  const years = getFyLabel().match(/\d{4}/g)
  return years && years.length >= 2 ? `FY ${years[0]}-${years[1].slice(2)}` : ''
}
export function clearSession() {
  localStorage.removeItem(SIGNED_IN_KEY)
  localStorage.removeItem(FY_KEY)
  localStorage.removeItem(FY_LABEL_KEY)
}

api.interceptors.response.use(
  (res) => {
    // a saved / deleted document moves the "next bill no" on: screens showing that preview listen for this
    const m = String(res.config?.method || 'get').toLowerCase()
    if (m !== 'get' && typeof window !== 'undefined') window.dispatchEvent(new Event('vt-doc-written'))
    return res
  },
  (error) => {
    // session ended (idle timeout / backend restart): back to the login page. A failed login itself is just an error.
    const url = String(error.config?.url || '')
    if (error.response?.status === 401 && isSignedIn() && !url.includes('/auth/login')) {
      clearSession()
      window.location.assign('/login')
    }
    return Promise.reject(error)
  }
)

// Small helpers so feature code reads cleanly: get/post/put/del/download
export const get = (url, config) => api.get(url, config).then((r) => r.data)
export const post = (url, data, config) => api.post(url, data, config).then((r) => r.data)
export const put = (url, data, config) => api.put(url, data, config).then((r) => r.data)
export const del = (url, config) => api.delete(url, config).then((r) => r.data)
export const download = (url, config) => api.get(url, { ...config, responseType: 'blob' }).then((r) => r.data)
