import { useState } from 'react'
import { Alert, Button, Card, FileButton, Group, Loader, Stack, Text } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { BookOpen, Download, Eye, Trash2, Upload } from 'lucide-react'
import { useAuth } from '../../hooks/useAuth'
import { useConfirm } from '../../components/ui/ConfirmProvider'
import * as manualApi from '../../api/endpoints/userManual'

const mb = (bytes) => `${((bytes || 0) / (1024 * 1024)).toFixed(1)} MB`

/**
 * Global Settings > User Manual (everyone). Lists the PDF guides kept on the server (backend/user_manuals/): View opens one in a
 * new tab, Download saves it. ADMIN can add, update or delete a guide by uploading a PDF; a file with the same name replaces the old one.
 */
export default function UserManualCard() {
  const qc = useQueryClient()
  const confirm = useConfirm()
  const { user } = useAuth()
  const isAdmin = String(user?.user_code || '').toUpperCase() === 'ADMIN'
  const [uploading, setUploading] = useState(false)
  const { data, isLoading, isError } = useQuery({ queryKey: ['user-manuals'], queryFn: manualApi.listManuals, staleTime: 60000 })
  const [busy, setBusy] = useState('')
  const manuals = Array.isArray(data) ? data : []

  const upload = async (file) => {
    if (!file) return
    if (!/\.pdf$/i.test(file.name)) { notifications.show({ message: 'Choose a PDF file', color: 'red' }); return }
    setUploading(true)
    try {
      const r = await manualApi.uploadManual(file)
      await qc.invalidateQueries({ queryKey: ['user-manuals'] })
      notifications.show({ message: r.replaced ? `Updated: ${r.title}` : `Added: ${r.title}`, color: 'green' })
    } catch (e) {
      notifications.show({ message: e?.response?.data?.detail || 'Could not upload the manual', color: 'red' })
    } finally {
      setUploading(false)
    }
  }

  const remove = async (m) => {
    const ok = await confirm({ title: `Delete "${m.title}"?`, message: 'The PDF is deleted from the server. This cannot be undone.', confirmLabel: 'Delete' })
    if (!ok) return
    setBusy(m.id + ':x')
    try {
      await manualApi.deleteManual(m.id)
      await qc.invalidateQueries({ queryKey: ['user-manuals'] })
      notifications.show({ message: `Deleted: ${m.title}`, color: 'green' })
    } catch (e) {
      notifications.show({ message: e?.response?.data?.detail || 'Could not delete the manual', color: 'red' })
    } finally {
      setBusy('')
    }
  }

  const open = async (m, save) => {
    setBusy(m.id + (save ? ':d' : ':v'))
    try {
      const blob = await manualApi.manualFile(m.id)
      const url = URL.createObjectURL(new Blob([blob], { type: 'application/pdf' }))
      if (save) {
        const a = document.createElement('a')
        a.href = url
        a.download = m.file_name
        a.click()
      } else {
        window.open(url, '_blank', 'noopener')
      }
      setTimeout(() => URL.revokeObjectURL(url), 60000)
    } catch (e) {
      notifications.show({ message: e?.response?.status === 404 ? 'That manual is no longer on the server' : 'Could not open the manual', color: 'red' })
    } finally {
      setBusy('')
    }
  }

  return (
    <Card withBorder radius="lg" p="md">
      <Group justify="space-between" wrap="wrap" gap="xs" mb="xs">
        <Group gap="xs"><BookOpen size={18} aria-hidden /><Text fw={700}>User Manual</Text></Group>
        {isAdmin && (
          <FileButton onChange={upload} accept="application/pdf">
            {(props) => <Button {...props} size="xs" color="kumkum" variant="light" leftSection={<Upload size={14} />} loading={uploading}>Update user manual</Button>}
          </FileButton>
        )}
      </Group>
      <Text size="sm" c="dimmed" mb="sm">Step-by-step guides with pictures. Open one to read it, or download a copy.</Text>
      {isLoading && <Loader size="sm" color="kumkum" />}
      {isError && <Alert color="red">Could not load the manuals.</Alert>}
      {!isLoading && !isError && manuals.length === 0 && <Text size="sm" c="dimmed">No manuals have been added yet.</Text>}
      <Stack gap="xs">
        {manuals.map((m) => (
          <Group key={m.id} justify="space-between" wrap="wrap" gap="xs" p="xs" style={{ border: '1px solid var(--vt-line)', borderRadius: 12 }}>
            <div style={{ minWidth: 0 }}>
              <Text fw={600} size="sm">{m.title}</Text>
              <Text size="xs" c="dimmed">PDF · {mb(m.size)}</Text>
            </div>
            <Group gap={6}>
              <Button size="xs" color="kumkum" leftSection={<Eye size={14} />} loading={busy === `${m.id}:v`} onClick={() => open(m, false)}>View</Button>
              <Button size="xs" color="kumkum" variant="light" leftSection={<Download size={14} />} loading={busy === `${m.id}:d`} onClick={() => open(m, true)}>Download</Button>
              {isAdmin && <Button size="xs" color="red" variant="light" leftSection={<Trash2 size={14} />} loading={busy === `${m.id}:x`} onClick={() => remove(m)}>Delete</Button>}
            </Group>
          </Group>
        ))}
      </Stack>
    </Card>
  )
}
