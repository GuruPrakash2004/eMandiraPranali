import { useCallback, useEffect, useRef, useState } from 'react'
import { Alert, Anchor, Badge, Button, Card, Group, Loader, Progress, Stack, Text, ThemeIcon } from '@mantine/core'
import { Check, CloudUpload, ExternalLink, Minus, TriangleAlert, X } from 'lucide-react'
import * as api from '../../api/endpoints/analytics'
import { useConfirm } from '../../components/ui/ConfirmProvider'
import './transfer.css'

const errText = (e) => e?.response?.data?.detail || e?.message || 'Something went wrong'
const mmss = (sec) => { const s = Math.max(0, Math.round(sec)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}` }
const num = (n) => Number(n || 0).toLocaleString('en-IN')

function describe(r, checkOnly) {
  if (r.Skipped) return 'not copied'
  if (checkOnly) return 'database only'
  if (r.Mode === 'unchanged') return 'nothing changed'
  if (r.Mode === 'delta') return `+${r.Added} new, ${r.Changed} updated, ${r.Removed} removed`
  if (r.Mode === 'full') return `full refresh${r.Reason ? ` (${r.Reason})` : ''}`
  return '-'
}

/** Weight = rows + a fixed cost per table, so small tables still move the bar. */
function progressOf(job) {
  let total = 0, done = 0, finished = 0, rows = 0, active = 0
  for (const s of job.Steps) {
    const w = s.Rows + 300
    if (s.State !== 'skip') { total += w; active++ }
    if (s.State === 'ok' || s.State === 'bad') { done += w; finished++; rows += s.Rows }
  }
  const running = job.Status === 'running'
  const fraction = !running && job.Status === 'done' ? 1 : total ? done / (total * 1.05) : 0
  const eta = running && done ? ((total * 1.05 - done) * job.ElapsedSeconds) / done : null
  return { percent: Math.round(Math.min(1, fraction) * 100), finished, active, rows, eta }
}

/** The 3D cube loader: animated while a transfer runs, still once it has finished. */
function TransferLoader({ running }) {
  return (
    <div className={`stx-loader${running ? '' : ' stx-still'}`} aria-hidden="true">
      <div className="stx-boxes">{[0, 1, 2, 3].map((i) => <div key={i} className="stx-cube"><b /><b /><b /><b /></div>)}</div>
    </div>
  )
}

function TableResult({ r, checkOnly }) {
  const kind = r.Skipped ? 'skip' : r.Ok ? 'ok' : 'bad'
  const warned = kind === 'ok' && r.Warnings.length > 0
  const passed = r.Checks.filter((c) => c.Ok).length
  const Icon = kind === 'bad' ? X : kind === 'skip' ? Minus : warned ? TriangleAlert : Check
  const color = kind === 'bad' ? 'red' : kind === 'skip' ? 'gray' : warned ? 'yellow' : 'teal'
  return (
    <details open={kind === 'bad'} style={{ borderTop: '1px solid var(--vt-line)', padding: '6px 0' }}>
      <summary style={{ cursor: 'pointer', listStyle: 'none' }}>
        <Group gap="xs" wrap="nowrap">
          <ThemeIcon size={20} radius="xl" variant="light" color={color}><Icon size={12} aria-label={kind === 'ok' ? 'OK' : kind === 'bad' ? 'Failed' : 'Skipped'} /></ThemeIcon>
          <Text fw={600} size="sm" style={{ flex: 1 }}>{r.Tab}</Text>
          {r.Skipped ? <Badge variant="light" color="gray" size="sm">skipped</Badge>
            : kind === 'bad' ? <Badge variant="light" color="red" size="sm">failed</Badge>
            : r.Warnings.length > 0 && <Badge variant="light" color="yellow" size="sm">{r.Warnings.length} {r.Warnings.length === 1 ? 'warning' : 'warnings'}</Badge>}
          <Text size="xs" c="dimmed">{r.Skipped ? '-' : `${num(r.Rows)} rows`}</Text>
        </Group>
      </summary>
      <Stack gap={2} pl={30} pt={6}>
        {!r.Skipped && <Text size="xs" c="dimmed">{checkOnly ? 'Checked' : 'Change'}: {describe(r, checkOnly)} · {passed} of {r.Checks.length} checks passed</Text>}
        {r.Checks.map((c) => <Text key={c.Name} size="xs" c={c.Ok ? undefined : 'red'}>{c.Ok ? '✓' : '✗'} {c.Name}{c.Detail ? ` (${c.Detail})` : ''}</Text>)}
        {r.Warnings.map((w) => <Text key={w} size="xs" c="yellow.8">! {w}</Text>)}
        {r.Skipped && <Text size="xs" c="yellow.8">{r.Reason}</Text>}
      </Stack>
    </details>
  )
}

/**
 * Transfer Data to Google Sheets: copy this temple's database to the sheet the dashboard reads from. Talks to
 * /analytics/transfer/*. A running transfer carries on if the page is closed; opening it again shows the progress.
 */
export default function TransferPanel({ onDone }) {
  const confirm = useConfirm()
  const [state, setState] = useState(null)
  const [job, setJob] = useState(null)
  const [msg, setMsg] = useState(null)       // { kind: 'bad' | 'ok', text }
  const poll = useRef(0)
  const alive = useRef(true)

  const refresh = useCallback(async () => {
    try {
      const st = await api.transferState()
      if (!alive.current) return
      setState(st)
      setJob(st.Job || null)
    } catch (e) { setMsg({ kind: 'bad', text: errText(e) }) }
  }, [])

  useEffect(() => { alive.current = true; refresh(); return () => { alive.current = false; clearTimeout(poll.current) } }, [refresh])

  const running = job?.Status === 'running'
  useEffect(() => {
    if (!running) return undefined
    poll.current = setTimeout(async () => {
      try {
        const j = await api.transferProgress()
        if (!alive.current) return
        if (!j) { setMsg({ kind: 'bad', text: 'The application restarted during the run. Run it again; that is safe.' }); refresh(); return }
        setJob(j)
        if (j.Status !== 'running') { refresh(); onDone?.() }
      } catch (e) {
        setMsg({ kind: 'bad', text: `Could not read the progress: ${errText(e)} Trying again...` })
        setJob((j) => (j ? { ...j } : j))      // re-arm the poll
      }
    }, 1000)
    return () => clearTimeout(poll.current)
  }, [running, job, refresh, onDone])

  async function start(force, checkOnly) {
    setMsg(null)
    try {
      const r = await api.transferStart({ force, checkOnly })
      if (!r.Ok) setMsg({ kind: 'bad', text: r.Message })
      setJob(await api.transferProgress())
    } catch (e) { setMsg({ kind: 'bad', text: errText(e) }) }
  }

  async function forceFull() {
    if (!(await confirm({ title: 'Rebuild every tab?', message: 'This clears and rewrites every tab of the Google Sheet from the database. It can take several minutes.', confirmLabel: 'Force full refresh' }))) return
    start(true, false)
  }

  if (!state) return <Group gap="xs"><Loader size="sm" color="kumkum" /><Text size="sm" c="dimmed">Loading...</Text></Group>
  if (state.Error_) return <Alert color="red" icon={<TriangleAlert size={16} />}>{state.Error_}</Alert>

  const setup = state.Setup
  const ready = setup.Problems.length === 0
  const p = job ? progressOf(job) : null
  const current = job && job.Status !== 'running' ? job : null

  return (
    <Stack gap="md">
      <Card withBorder radius="lg" padding="md">
        <Stack gap="sm">
          <Group justify="space-between" wrap="wrap">
            <Group gap="sm" wrap="nowrap">
              <ThemeIcon size={36} radius="md" variant="light" color="gold"><CloudUpload size={18} aria-hidden /></ThemeIcon>
              <div>
                <Text fw={700}>Transfer Data to Google Sheets</Text>
                <Text size="xs" c="dimmed">{state.Database} ({state.Instance}) → Google Sheet</Text>
              </div>
            </Group>
            <Text size="xs" c="dimmed">Last transfer: {state.LastRun || 'never'}</Text>
          </Group>

          <Group gap="xs">
            <Button color="kumkum" disabled={running || !ready} title={ready ? '' : 'The connection settings are not finished.'} onClick={() => start(false, false)}>Transfer to Google Sheets</Button>
            <Button variant="light" color="kumkum" disabled={running} title="Reads and checks the database only. Nothing is sent to Google." onClick={() => start(false, true)}>Check data</Button>
            <Button variant="subtle" color="gray" size="xs" disabled={running || !ready} onClick={forceFull}>Force full refresh</Button>
          </Group>

          {msg && <Alert color={msg.kind === 'ok' ? 'teal' : 'red'} icon={<TriangleAlert size={16} />}>{msg.text}</Alert>}
          {!ready && (
            <Alert color="yellow" icon={<TriangleAlert size={16} />} title="Not ready yet">
              <Stack gap={2}>
                {setup.Problems.map((t) => <Text key={t} size="sm">{t}</Text>)}
                {!setup.CanManage && <Text size="sm">Ask the Admin to finish the settings.</Text>}
                {setup.CanManage && <Text size="sm">Finish them in Global Settings &gt; Google Sheet Settings.</Text>}
              </Stack>
            </Alert>
          )}
        </Stack>
      </Card>

      {job && (
        <Card withBorder radius="lg" padding="md" aria-live="polite">
          <Stack gap="sm">
            <Group gap="md" wrap="nowrap" align="center">
              <TransferLoader running={running} />
              <Stack gap={6} style={{ flex: 1, minWidth: 0 }}>
                <Text fw={600} size="sm">{job.CheckOnly ? 'Database check: ' : ''}{job.Phase}</Text>
                <Group gap="md" wrap="wrap">
                  <Text size="xs" c="dimmed">Elapsed <b>{mmss(job.ElapsedSeconds)}</b></Text>
                  {running && <Text size="xs" c="dimmed">Time left <b>{p.eta == null ? 'estimating' : `~${mmss(p.eta)}`}</b></Text>}
                  <Text size="xs" c="dimmed">Tables <b>{p.finished} / {p.active}</b></Text>
                  <Text size="xs" c="dimmed">Rows <b>{num(p.rows)}</b></Text>
                </Group>
                <Progress value={p.percent} color={running ? 'kumkum' : job.Ok ? 'teal' : 'red'} animated={running} aria-label="Transfer progress" />
              </Stack>
            </Group>
            {running && (
              <Stack gap={2}>
                {job.Steps.map((s) => (
                  <Group key={s.Tab} justify="space-between" title={s.Note || undefined}>
                    <Text size="xs" c={s.State === 'bad' ? 'red' : s.State === 'skip' ? 'dimmed' : undefined} fw={s.State === 'run' ? 700 : 400}>{s.Tab} ({num(s.Rows)} rows)</Text>
                    <Text size="xs" c="dimmed">{s.State === 'skip' ? 'skipped' : s.State === 'ok' || s.State === 'bad' ? `${s.Seconds}s` : ''}</Text>
                  </Group>
                ))}
              </Stack>
            )}
            {current && <Alert color={current.Ok ? 'teal' : 'red'} icon={current.Ok ? <Check size={16} /> : <TriangleAlert size={16} />}>{current.Message}</Alert>}
            {current && !current.CheckOnly && current.Ok && (
              <Group gap="xs">
                {state.SheetUrl && <Anchor href={state.SheetUrl} target="_blank" rel="noopener noreferrer" size="sm"><Group gap={4}>See Google Sheet <ExternalLink size={13} aria-hidden /></Group></Anchor>}
              </Group>
            )}
          </Stack>
        </Card>
      )}

      {job && job.Results.length > 0 && (
        <Card withBorder radius="lg" padding="md">
          <Text fw={600} size="sm" mb={4}>Table details</Text>
          {job.Results.map((r) => <TableResult key={r.Tab} r={r} checkOnly={job.CheckOnly} />)}
        </Card>
      )}
    </Stack>
  )
}
