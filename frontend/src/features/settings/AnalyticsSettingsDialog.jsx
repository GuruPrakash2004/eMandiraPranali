import { useEffect, useState } from 'react'
import { Alert, Badge, Button, ColorInput, Group, Loader, Modal, NumberInput, Stack, Switch, Table, Tabs, Text, TextInput, Title, Tooltip, UnstyledButton } from '@mantine/core'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { BarChart3, Check, Copy, TriangleAlert } from 'lucide-react'
import * as api from '../../api/endpoints/analytics'

const errText = (e) => e?.response?.data?.detail || e?.message || 'Something went wrong'

// The sheet's ID out of a pasted link (".../spreadsheets/d/<id>/edit...") or a bare ID; '' when it is neither.
const SHEET_URL_ID = /\/spreadsheets\/d\/([A-Za-z0-9_-]{20,})/
function sheetIdOf(value) {
  const v = (value || '').trim()
  const m = v.match(SHEET_URL_ID)
  if (m) return m[1]
  return /^[A-Za-z0-9_-]{20,}$/.test(v) ? v : ''
}

// Copy to the clipboard; the textarea route also works on a plain-http page, where navigator.clipboard is unavailable.
async function copyText(text) {
  try {
    if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(text); return true }
  } catch { /* fall through */ }
  const ta = document.createElement('textarea')
  ta.value = text
  ta.style.cssText = 'position:fixed;opacity:0'
  document.body.appendChild(ta)
  ta.select()
  let ok = false
  try { ok = document.execCommand('copy') } catch { ok = false }
  document.body.removeChild(ta)
  return ok
}

function CopyEmail({ email }) {
  const [done, setDone] = useState(false)
  async function click() {
    if (await copyText(email)) { setDone(true); setTimeout(() => setDone(false), 1800) }
  }
  return (
    <Tooltip label={done ? 'Copied' : 'Click to copy'} withArrow>
      <UnstyledButton onClick={click} aria-label={`Copy ${email}`} style={{ display: 'inline-flex', alignItems: 'center', gap: 4, fontWeight: 700, color: 'var(--vt-accent)', textDecoration: 'underline dotted' }}>
        {email}{done ? <Check size={13} aria-hidden /> : <Copy size={13} aria-hidden />}
      </UnstyledButton>
    </Tooltip>
  )
}

function ConnectionTab() {
  const qc = useQueryClient()
  const { data, isLoading, error } = useQuery({ queryKey: ['analytics-settings'], queryFn: api.settingsGet, staleTime: 0 })
  const [form, setForm] = useState(null)
  const [msg, setMsg] = useState(null)

  useEffect(() => {
    if (data && !form) setForm({ sheet: data.Sheet.SpreadsheetId, encrypt: data.Sheet.Encrypt, cacheMinutes: data.CacheMinutes, headerColor: data.HeaderColor, dailyAt: data.DailyAt || '' })
  }, [data, form])

  const body = () => ({ sheet: form.sheet, encrypt: form.encrypt, cacheMinutes: Number(form.cacheMinutes) || 10, headerColor: form.headerColor, dailyAt: form.dailyAt })
  const show = (r) => setMsg({ kind: r.Ok ? 'teal' : 'red', text: r.Message })
  const save = useMutation({ mutationFn: () => api.settingsSave(body()), onSuccess: (r) => { show(r); qc.invalidateQueries({ queryKey: ['analytics-settings'] }); qc.invalidateQueries({ queryKey: ['analytics-me'] }) }, onError: (e) => setMsg({ kind: 'red', text: errText(e) }) })
  const test = useMutation({ mutationFn: () => api.settingsTest(body()), onSuccess: show, onError: (e) => setMsg({ kind: 'red', text: errText(e) }) })
  const makeKey = useMutation({ mutationFn: api.settingsCreateKey, onSuccess: (r) => { show(r); qc.invalidateQueries({ queryKey: ['analytics-settings'] }) }, onError: (e) => setMsg({ kind: 'red', text: errText(e) }) })

  if (error) return <Alert color="red" icon={<TriangleAlert size={16} />}>{errText(error)}</Alert>
  if (isLoading || !form) return <Loader size="sm" color="kumkum" />
  const set = (k) => (v) => setForm((f) => ({ ...f, [k]: v }))
  const sheetId = sheetIdOf(form.sheet)

  return (
    <Stack gap="sm">
      <Text size="xs" c="dimmed">{data.Database} ({data.Instance}). Share the Google Sheet with {data.Sheet.ServiceAccountEmail ? <CopyEmail email={data.Sheet.ServiceAccountEmail} /> : <b>the service account (key missing)</b>} as Editor.</Text>
      {data.Sheet.Problems.length > 0 && (
        <Alert color="yellow" icon={<TriangleAlert size={16} />} title="Still missing">
          {data.Sheet.Problems.map((p) => <Text key={p} size="sm">{p}</Text>)}
        </Alert>
      )}
      {data.Sheet.Title && <Text size="sm">Sheet name: <b>{data.Sheet.Title}</b> <Text component="span" size="xs" c="dimmed">(saved sheet)</Text></Text>}
      <TextInput label="Google Sheet link or ID" value={form.sheet} onChange={(e) => set('sheet')(e.currentTarget.value)} placeholder="https://docs.google.com/spreadsheets/d/..."
        error={form.sheet.trim() && !sheetId ? 'That is not a Google Sheet link or ID.' : undefined}
        description={sheetId ? <>Sheet ID: <b style={{ userSelect: 'all', wordBreak: 'break-all' }}>{sheetId}</b></> : undefined} />
      <Group align="flex-end" gap="md" wrap="wrap">
        <NumberInput label="Keep dashboard data (minutes)" min={1} max={1440} value={form.cacheMinutes} onChange={set('cacheMinutes')} w={220} />
        <TextInput label="Transfer every day at (HH:MM, empty = off)" value={form.dailyAt} onChange={(e) => set('dailyAt')(e.currentTarget.value)} placeholder="02:30" w={280} />
        <ColorInput label="Sheet header colour" value={form.headerColor} onChange={set('headerColor')} format="hex" w={180} />
      </Group>
      <Group gap="md">
        <Switch checked={form.encrypt} onChange={(e) => set('encrypt')(e.currentTarget.checked)} label="Encrypt confidential columns in the sheet" color="kumkum" />
        {data.Sheet.CanCreateKey && <Button size="xs" variant="light" color="kumkum" loading={makeKey.isPending} onClick={() => makeKey.mutate()}>Create encryption key</Button>}
      </Group>
      {data.Model?.trained_at && <Text size="xs" c="dimmed">Recommendations model trained on {data.Model.rows} bookings ({data.Model.trained_at}).</Text>}
      {msg && <Alert color={msg.kind} icon={msg.kind === 'teal' ? <Check size={16} /> : <TriangleAlert size={16} />}>{msg.text}</Alert>}
      <Group justify="flex-end" gap="xs">
        <Button variant="light" color="kumkum" loading={test.isPending} onClick={() => test.mutate()}>Test connection</Button>
        <Button color="kumkum" loading={save.isPending} onClick={() => save.mutate()}>Save</Button>
      </Group>
    </Stack>
  )
}

function AccessLogTab() {
  const { data, isLoading, error } = useQuery({ queryKey: ['analytics-audit'], queryFn: api.auditLog, staleTime: 0 })
  if (error) return <Alert color="red" icon={<TriangleAlert size={16} />}>{errText(error)}</Alert>
  if (isLoading) return <Loader size="sm" color="kumkum" />
  const items = data?.Items || []
  if (!items.length) return <Text size="sm" c="dimmed">Nothing has been logged yet.</Text>
  return (
    <Table.ScrollContainer minWidth={560} mah="50vh">
      <Table striped highlightOnHover stickyHeader>
        <Table.Thead><Table.Tr><Table.Th>When</Table.Th><Table.Th>Who</Table.Th><Table.Th>What</Table.Th><Table.Th>Detail</Table.Th></Table.Tr></Table.Thead>
        <Table.Tbody>
          {items.map((i, n) => (
            <Table.Tr key={n}>
              <Table.Td><Text size="xs">{i.At}</Text></Table.Td>
              <Table.Td><Text size="xs">{i.User}</Text></Table.Td>
              <Table.Td><Badge variant="light" color="gold" size="sm">{i.Action}</Badge></Table.Td>
              <Table.Td><Text size="xs" c="dimmed">{i.Detail}</Text></Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </Table.ScrollContainer>
  )
}

/** Global Settings > Other Settings > Google Sheet Settings (ADMIN): where the data goes, the daily transfer, who did what. */
export default function AnalyticsSettingsDialog({ onClose }) {
  return (
    <Modal opened onClose={onClose} size="xl" radius="lg" title={<Group gap="xs"><BarChart3 size={18} aria-hidden /><Title order={4}>Google Sheet Settings</Title></Group>}>
      <Tabs defaultValue="connection" color="kumkum">
        <Tabs.List mb="sm">
          <Tabs.Tab value="connection">Connection</Tabs.Tab>
          <Tabs.Tab value="log">Access log</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="connection"><ConnectionTab /></Tabs.Panel>
        <Tabs.Panel value="log"><AccessLogTab /></Tabs.Panel>
      </Tabs>
    </Modal>
  )
}
