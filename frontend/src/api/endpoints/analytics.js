import { get, post } from '../api'

// Seva Analytics (backend/app/analytics, served by the main API): transfer to Google Sheet, dashboard, PIN, settings.
export const analyticsMe = () => get('/analytics/me')

export const transferState = () => post('/analytics/transfer/state', {})
export const transferProgress = () => post('/analytics/transfer/progress', {})
export const transferStart = (body) => post('/analytics/transfer/start', body)

export const dashboardScreen = (body) => post('/analytics/dashboard/screen', body)
export const pinStatus = () => post('/analytics/pin/status', {})
export const pinSet = (body) => post('/analytics/pin/set', body)
export const revealConfidential = (body) => post('/analytics/confidential/reveal', body)


export const settingsGet = () => post('/analytics/settings/get', {})
export const settingsSave = (body) => post('/analytics/settings/save', body)
export const settingsTest = (body) => post('/analytics/settings/test', body)
export const settingsCreateKey = () => post('/analytics/settings/create-key', {})
export const auditLog = () => post('/analytics/audit', {})
