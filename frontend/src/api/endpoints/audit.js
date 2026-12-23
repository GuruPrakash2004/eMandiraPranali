import { del, get } from '../api'

export const getAuditFilters = () => get('/audit-log/filters')
export const listAuditLog = (params) => get('/audit-log', { params })
export const purgeAuditLog = (before) => del('/audit-log', { params: { before } })
export const auditDocuments = (kind) => get('/audit-log/documents', { params: { kind } })

// Reprint Monitor (ADMIN only) - fraud control: who printed what, how many times
export const getPrintAuditSummary = (params) => get('/audit-log/prints/summary', { params })
export const getPrintBillHistory = (docId, recordId) => get(`/audit-log/prints/bill/${docId}/${recordId}`)
