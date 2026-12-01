import { api, del, get, download } from '../api'

// User manuals (PDFs kept on the server in backend/user_manuals/, see backend/app/api/v1/user_manual.py).
export const listManuals = () => get('/user-manual')
export const manualFile = (id) => download(`/user-manual/${encodeURIComponent(id)}/file`)
export const uploadManual = (file) => {
  const fd = new FormData()
  fd.append('file', file)
  return api.post('/user-manual', fd).then((r) => r.data)
}
export const deleteManual = (id) => del(`/user-manual/${encodeURIComponent(id)}`)
