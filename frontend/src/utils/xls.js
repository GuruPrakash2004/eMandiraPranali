import { notifications } from '@mantine/notifications'
import { api } from '../api/api'

/** Save a Blob as a file download. */
export function saveBlob(blob, filename) {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  URL.revokeObjectURL(url)
}

/** A cell as the file gets it: text / number / date only. A React element or any object is reduced to its text, never sent as an object. */
export function plainCell(v) {
  if (v === null || v === undefined) return ''
  if (typeof v === 'number') return Number.isFinite(v) ? v : ''
  if (typeof v === 'string' || typeof v === 'boolean') return v
  if (v instanceof Date) return Number.isNaN(v.getTime()) ? '' : `${String(v.getDate()).padStart(2, '0')}/${String(v.getMonth() + 1).padStart(2, '0')}/${v.getFullYear()}`
  if (Array.isArray(v)) return v.map(plainCell).filter((x) => x !== '').join(', ')
  if (typeof v === 'object' && v.props) return plainCell(v.props.children) // a React element: keep what it shows
  return ''
}

/**
 * Download rows as an Excel 97-2003 (.xls) file — the only spreadsheet format the app exports. The server builds the
 * file (POST /export/xls). columns: [{ label, key? , value?(row) }].
 */
export async function downloadXls(filename, rows, columns, title) {
  const name = String(filename || 'export').replace(/\.(csv|xlsx?)$/i, '')
  try {
    const blob = await api
      .post(
        '/export/xls',
        { filename: name, sheet: name.slice(0, 31), title: title || name, headers: columns.map((c) => c.label), rows: rows.map((r) => columns.map((c) => plainCell(c.value ? c.value(r) : r[c.key]))) },
        { responseType: 'blob' },
      )
      .then((r) => r.data)
    saveBlob(blob, `${name}.xls`)
  } catch (e) {
    let msg = 'Could not export to Excel'
    try {
      msg = JSON.parse(await e.response.data.text()).detail || msg
    } catch {
      /* keep the generic message */
    }
    notifications.show({ message: msg, color: 'red' })
  }
}
