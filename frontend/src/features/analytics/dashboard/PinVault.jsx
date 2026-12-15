import { useEffect, useRef, useState } from 'react'
import { Alert, Button, Group, PinInput, Stack, Text } from '@mantine/core'
import { Lock, LockOpen } from 'lucide-react'
import * as api from '../../../api/endpoints/analytics'

const LENGTH = 4
const errText = (e) => e?.response?.data?.detail || e?.message || 'Something went wrong'
const mmss = (s) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`

/**
 * "Confidential details": a table with locked (encrypted) columns is unlocked with the viewer's own 4-digit PIN. The server
 * checks the PIN and sends the values only in that answer; they show in the table for the allowed time, then lock again.
 */
export default function PinVault({ names, gridKey, view, filters, onShow }) {
  const [mode, setMode] = useState('locked')        // locked | ask | create | change | open
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [pin, setPin] = useState('')
  const [pins, setPins] = useState({ current: '', first: '', second: '' })
  const [left, setLeft] = useState(0)
  const until = useRef(0)

  const lock = (text = '') => { until.current = 0; onShow(null); setMode('locked'); setNote(text); setPin(''); setPins({ current: '', first: '', second: '' }) }
  useEffect(() => () => onShow(null), []) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (mode !== 'open') return undefined
    const tick = () => {
      const s = Math.max(0, Math.round((until.current - Date.now()) / 1000))
      if (!s) { lock('Locked again.'); return }
      setLeft(s)
    }
    tick()
    const t = setInterval(tick, 1000)
    document.addEventListener('visibilitychange', tick)   // a clock time, not a tick count: background tabs slow timers
    return () => { clearInterval(t); document.removeEventListener('visibilitychange', tick) }
  }, [mode]) // eslint-disable-line react-hooks/exhaustive-deps

  async function begin() {
    setBusy(true)
    try {
      const s = await api.pinStatus()
      if (!s.Ok) { lock(s.Message); return }
      if (s.LockedMinutes) { lock(`Too many wrong attempts. Try again in ${s.LockedMinutes} minutes.`); return }
      setNote('')
      setMode(s.HasPin ? 'ask' : 'create')
    } catch (e) { lock(errText(e)) } finally { setBusy(false) }
  }

  async function reveal(typed) {
    if (busy) return
    if (typed.length < LENGTH) { setNote(`Type all ${LENGTH} digits.`); return }
    setBusy(true); setNote('Checking...')
    try {
      const r = await api.revealConfidential({ view, filters, key: gridKey, pin: typed })
      if (r.Ok) { until.current = Date.now() + r.Seconds * 1000; setPin(''); setNote(''); onShow(r.Grid); setMode('open'); return }
      setNote(r.Message)
    } catch (e) { setNote(errText(e)) } finally { setBusy(false) }
    setPin('')
  }

  async function savePin(changing) {
    setBusy(true); setNote('Saving...')
    try {
      const r = await api.pinSet({ current: changing ? pins.current : '', pin: pins.first, confirm: pins.second })
      if (r.Ok) { setPins({ current: '', first: '', second: '' }); setNote(''); setMode('ask'); return }
      setNote(r.Message)
      setPins({ current: '', first: '', second: '' })
    } catch (e) { setNote(errText(e)) } finally { setBusy(false) }
  }

  const open = mode === 'open'
  const Icon = open ? LockOpen : Lock
  const status = { locked: `Locked · ${names.length} ${names.length === 1 ? 'field' : 'fields'}`, ask: 'Enter your PIN', create: 'Create your PIN', change: 'Change your PIN', open: 'Unlocked' }[mode]
  const cells = (value, onChange, label, onComplete) => (
    <PinInput mask type="number" length={LENGTH} value={value} onChange={onChange} onComplete={onComplete} aria-label={label} oneTimeCode={false} autoComplete="off" />
  )

  return (
    <div className={`an-panel an-vault an-block${open ? ' open' : ''}`}>
      <Group gap="sm" wrap="nowrap" mb="xs">
        <Icon size={20} aria-hidden />
        <div><Text fw={700}>Confidential details</Text><Text size="xs" c="dimmed">{status}</Text></div>
      </Group>

      {mode === 'locked' && (
        <Stack gap="xs">
          <dl className="an-vaultgrid">{names.map((n) => <div key={n} className="an-vaulttile"><dt>{n}</dt><dd>••••</dd></div>)}</dl>
          <Group gap="sm"><Button color="kumkum" size="xs" loading={busy} onClick={begin}>Unlock with my PIN</Button><Text size="xs" c="dimmed">{note || 'Only you can unlock these columns, with your own PIN.'}</Text></Group>
        </Stack>
      )}

      {mode === 'ask' && (
        <Stack gap="xs" align="flex-start">
          {cells(pin, setPin, `Your ${LENGTH}-digit PIN`, reveal)}
          {note && <Text size="sm" role="status">{note}</Text>}
          <Group gap="sm">
            <Button color="kumkum" size="xs" loading={busy} onClick={() => reveal(pin)}>Show details</Button>
            <Button variant="subtle" size="xs" onClick={() => { setNote(''); setMode('change') }}>Change PIN</Button>
            <Button variant="subtle" color="gray" size="xs" onClick={() => lock()}>Cancel</Button>
          </Group>
          <Text size="xs" c="dimmed">Forgot your PIN? Ask the administrator to reset it, then create a new one.</Text>
        </Stack>
      )}

      {(mode === 'create' || mode === 'change') && (
        <Stack gap="xs" align="flex-start">
          <Text size="sm" c="dimmed">{mode === 'change' ? 'Enter your current PIN and choose a new one.' : `First time: create your own ${LENGTH}-digit PIN. Nobody else can see or use it.`}</Text>
          {mode === 'change' && <><Text size="xs" fw={600}>Your current PIN</Text>{cells(pins.current, (v) => setPins((p) => ({ ...p, current: v })), 'Your current PIN')}</>}
          <Text size="xs" fw={600}>New {LENGTH}-digit PIN</Text>{cells(pins.first, (v) => setPins((p) => ({ ...p, first: v })), 'New PIN')}
          <Text size="xs" fw={600}>The new PIN again</Text>{cells(pins.second, (v) => setPins((p) => ({ ...p, second: v })), 'The new PIN again')}
          {note && <Text size="sm" role="status">{note}</Text>}
          <Group gap="sm">
            <Button color="kumkum" size="xs" loading={busy} onClick={() => savePin(mode === 'change')}>{mode === 'change' ? 'Change PIN' : 'Create PIN'}</Button>
            <Button variant="subtle" color="gray" size="xs" onClick={() => lock()}>Cancel</Button>
          </Group>
        </Stack>
      )}

      {open && (
        <Group gap="sm">
          <Text size="sm" c="dimmed">The table below shows {names.join(', ')} until it locks again.</Text>
          <Button variant="light" color="kumkum" size="xs" onClick={() => lock()}>Lock now</Button>
          <Text size="xs" c="dimmed">Locks in {mmss(left)}</Text>
        </Group>
      )}
      {!open && mode !== 'locked' && note?.startsWith('Locked') && <Alert color="gray" mt="xs">{note}</Alert>}
    </div>
  )
}
