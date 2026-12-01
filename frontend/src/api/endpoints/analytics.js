import { get } from '../api'

// Seva Analytics sidecar: is it set up / running, and a one-time sign-in link to one of its pages.
export const analyticsStatus = () => get('/analytics/status')
export const analyticsLink = (page = '/', theme, embed = false) => get('/analytics/link', { params: { page, theme, embed: embed ? 'true' : undefined } })
