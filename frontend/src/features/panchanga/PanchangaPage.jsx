import { useConfirm } from '../../components/ui/ConfirmProvider'
import { useMemo, useState } from 'react'
import { ActionIcon, Button, Card, Chip, Group, Modal, Select, Stack, Text, TextInput, Title, Tooltip } from '@mantine/core'
import { DatePickerInput } from '../../components/ui/AppDates'
import { CalendarRange, FileSpreadsheet, FileUp, Flag, MoonStar, Plus, RefreshCw, Search, X } from 'lucide-react'
import { downloadXls } from '../../utils/xls'
import { notifications } from '@mantine/notifications'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import * as panchangaApi from '../../api/endpoints/panchanga'
import EmptyState from '../../components/ui/EmptyState'
import { oleColorToCss } from '../../utils/color'
import { WEEKDAY_LABELS, datesInRange } from '../../utils/dateRange'
import { PanchangaSymbol, symbolFor } from './symbols'
import { PanchangaImportDialog, RathothsavaDialog } from './PanchangaTools'
import useRights from '../../hooks/useRights'

const GOPURAM_MARK = '/illustrations/gopuram-mark.svg'
const WD = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']

// "Nov 2026" style options for the From/To month combos, a few years either side of today - same idea as the
// legacy form's month/year dropdowns (frmUtlPanchanga: cboMonth/cboYear), just one combo per side here.
function monthOptions() {
  const out = []
  const start = dayjs().subtract(3, 'year').startOf('year')
  for (let i = 0; i < 84; i++) {
    const m = start.add(i, 'month')
    out.push({ value: m.format('YYYY-MM'), label: m.format('MMM YYYY') })
  }
  return out
}
const MONTH_OPTIONS = monthOptions()

export default function PanchangaPage() {
  const rights = useRights()
  const confirm = useConfirm()
  const queryClient = useQueryClient()
  const today = dayjs().startOf('day')
  const [from, setFrom] = useState(today.format('YYYY-MM'))
  const [to, setTo] = useState(today.format('YYYY-MM'))
  const [search, setSearch] = useState('')
  const [editDay, setEditDay] = useState(null)
  const [editNames, setEditNames] = useState([''])
  const [saving, setSaving] = useState(false)
  const [bulkOpen, setBulkOpen] = useState(false)
  const [importOpen, setImportOpen] = useState(false)
  const [rathOpen, setRathOpen] = useState(false)
  const [bulkRange, setBulkRange] = useState([null, null])
  const [bulkDays, setBulkDays] = useState([])
  const [bulkName, setBulkName] = useState('')

  const fromM = dayjs(`${from}-01`)
  const toM = dayjs(`${to}-01`).endOf('month')
  // From after To: swap what is actually queried, rather than show nothing
  const rangeStart = fromM.isAfter(toM) ? toM.startOf('month') : fromM
  const rangeEnd = fromM.isAfter(toM) ? fromM.endOf('month') : toM

  const { data, isLoading, isFetching, refetch } = useQuery({
    queryKey: ['panchanga', rangeStart.format('YYYY-MM-DD'), rangeEnd.format('YYYY-MM-DD')],
    queryFn: () => panchangaApi.listPanchanga(rangeStart.format('YYYY-MM-DD'), rangeEnd.format('YYYY-MM-DD')),
  })
  const byDate = Object.fromEntries((data || []).map((d) => [d.date, d]))
  const { data: eventMaster = [] } = useQuery({ queryKey: ['panchanga-events'], queryFn: panchangaApi.listPanchangaEvents, staleTime: 60_000 })
  const eventNames = eventMaster.map((e) => e.name)
  const todayIso = today.format('YYYY-MM-DD')
  const events = (data || []).filter((d) => d.name).sort((a, b) => a.date.localeCompare(b.date))

  // Legend: every distinct colour actually in play this range, same idea as the legacy vsfClrCode grid
  const legend = useMemo(() => {
    const byColor = new Map()
    for (const e of eventMaster) {
      if (!e.color) continue
      const css = oleColorToCss(e.color)
      if (!css) continue
      if (!byColor.has(css)) byColor.set(css, [])
      byColor.get(css).push(e.name)
    }
    return [...byColor.entries()].map(([css, names]) => ({ css, label: names.join(', ') }))
  }, [eventMaster])

  // One row per month in range; columns are a fixed weekly cycle (col i's weekday = WD[i % 7]), so every month's
  // days line up under their true weekday and Sundays form one solid vertical band - the legacy form's rolling
  // multi-month table, done with a formula that cannot drift out of alignment.
  const months = useMemo(() => {
    const list = []
    let m = rangeStart.startOf('month')
    while (!m.isAfter(rangeEnd)) {
      list.push(m)
      m = m.add(1, 'month')
    }
    return list
  }, [rangeStart, rangeEnd])
  const monthRows = months.map((m) => {
    const dim = m.daysInMonth()
    const lead = m.day()
    return { m, lead, dim, cols: lead + dim }
  })
  const colCount = Math.max(35, Math.ceil(Math.max(1, ...monthRows.map((r) => r.cols)) / 7) * 7)

  function openDay(iso) {
    setEditDay(iso)
    setEditNames(byDate[iso]?.names?.length ? [...byDate[iso].names] : [''])
  }

  async function onSaveDay() {
    const picked = editNames.map((n) => (n || '').trim()).filter(Boolean)
    if (!picked.length && !(await confirm({ title: 'Clear this day?', message: 'The details of this day will be removed.', confirmLabel: 'Clear' }))) return
    setSaving(true)
    try {
      if (picked.length) await panchangaApi.setPanchangaDay(editDay, picked)
      else await panchangaApi.deletePanchangaDay(editDay)
      notifications.show({ message: 'Updated Successfully', color: 'teal' })
      setEditDay(null)
      queryClient.invalidateQueries({ queryKey: ['panchanga'] })
      refetch()
    } catch (err) {
      notifications.show({ message: err?.response?.data?.detail || 'Save failed', color: 'red' })
    } finally {
      setSaving(false)
    }
  }

  const bulkDates = datesInRange(bulkRange[0], bulkRange[1], bulkDays, 400)
  async function onSaveBulk() {
    if (!bulkDates.length) return notifications.show({ message: 'No date in that range falls on the chosen days', color: 'red' })
    if (!bulkName.trim() && !(await confirm({ title: 'Clear these days?', message: `The event name will be removed from ${bulkDates.length} days.`, confirmLabel: 'Clear' }))) return
    setSaving(true)
    try {
      await panchangaApi.setPanchangaBulk(bulkDates, bulkName.trim())
      notifications.show({ message: `${bulkDates.length} days updated`, color: 'teal' })
      setBulkOpen(false)
      queryClient.invalidateQueries({ queryKey: ['panchanga'] })
      refetch()
    } catch (err) {
      notifications.show({ message: err?.response?.data?.detail || 'Save failed', color: 'red' })
    } finally {
      setSaving(false)
    }
  }

  function onSearch() {
    const d = dayjs(search, ['DD-MM-YYYY', 'DD/MM/YYYY', 'YYYY-MM-DD'], true)
    if (!d.isValid()) return notifications.show({ message: 'Type a date like 26-12-2026', color: 'yellow' })
    setFrom(d.format('YYYY-MM'))
    setTo(d.format('YYYY-MM'))
    openDay(d.format('YYYY-MM-DD'))
  }

  function exportGrid() {
    const rows = []
    for (const { m, lead, dim } of monthRows) {
      const row = { Months: m.format('MMM YY') }
      for (let c = 0; c < colCount; c++) row[WD[c % 7] + '_' + c] = ''
      for (let day = 1; day <= dim; day++) {
        const col = lead + day - 1
        const iso = m.date(day).format('YYYY-MM-DD')
        row[WD[col % 7] + '_' + col] = byDate[iso] ? `${day} (${byDate[iso].name})` : day
      }
      rows.push(row)
    }
    const columns = [{ label: 'Months', key: 'Months' }, ...Array.from({ length: colCount }, (_, c) => ({ label: WD[c % 7], key: WD[c % 7] + '_' + c }))]
    downloadXls(`Panchanga ${rangeStart.format('MMM-YYYY')} to ${rangeEnd.format('MMM-YYYY')}.xls`, rows, columns)
  }

  return (
    <>
    <Stack gap="md" className="vt-rise vt-pg-page">
      <Group justify="space-between" align="center" wrap="wrap" gap="md" className="vt-pg-head">
        <Group gap="sm" wrap="nowrap">
          <img src={GOPURAM_MARK} alt="" aria-hidden style={{ height: 40, width: 40 }} />
          <div>
            <Title order={2}>Panchanga</Title>
            <Text size="sm" c="dimmed">Temple calendar. Click a day to set or change its event.</Text>
          </div>
        </Group>
        <Group gap="xs" wrap="wrap">
          {rights.edit && (
            <Button variant="default" size="sm" leftSection={<FileUp size={16} />} onClick={() => setImportOpen(true)}>Import from Excel</Button>
          )}
          <Button variant="default" size="sm" leftSection={<FileSpreadsheet size={16} />} disabled={!monthRows.length} onClick={exportGrid}>Export Grid to Excel</Button>
          {rights.edit && (
            <Button variant="default" size="sm" leftSection={<Flag size={16} />} onClick={() => setRathOpen(true)}>Rathothsava Date</Button>
          )}
          {rights.edit && (
            <Button variant="default" size="sm" leftSection={<CalendarRange size={16} />} onClick={() => setBulkOpen(true)}>Set many days</Button>
          )}
        </Group>
      </Group>

      <div className="vt-pg-body">
        {/* the rolling multi-month table: one row per month, columns a fixed Sun..Sat cycle so every column is always
            the same weekday - scroll right for months that run past the visible columns */}
        <Card withBorder p={0} className="vt-pg-rollwrap">
          <div className="vt-pg-roll" style={{ '--pg-cols': colCount }}>
            <div className="vt-pg-rollhead">
              <div className="vt-pg-rollcorner">Months</div>
              {Array.from({ length: colCount }, (_, c) => (
                <div key={c} className={`vt-pg-rollwd${c % 7 === 0 ? ' sun' : ''}`}>{WD[c % 7]}</div>
              ))}
            </div>
            {isLoading ? (
              <div className="vt-pg-rollrow"><Text size="sm" c="dimmed" p="md">Loading…</Text></div>
            ) : monthRows.length === 0 ? (
              <EmptyState icon={CalendarRange} title="Pick a From / To month" hint="Choose the range at the bottom to see its days." />
            ) : (
              monthRows.map(({ m, lead, dim }) => (
                <div key={m.format('YYYY-MM')} className="vt-pg-rollrow">
                  <div className="vt-pg-rowlabel">{m.format('MMM YY')}</div>
                  {Array.from({ length: colCount }, (_, c) => {
                    const day = c - lead + 1
                    if (day < 1 || day > dim) return <div key={c} className={`vt-pg-rollcell vt-pg-blank${c % 7 === 0 ? ' sun' : ''}`} />
                    const d = m.date(day)
                    const iso = d.format('YYYY-MM-DD')
                    const entry = byDate[iso]
                    const color = oleColorToCss(entry?.color)
                    const isToday = iso === todayIso
                    const cls = ['vt-pg-rollcell', entry ? 'has' : '', isToday ? 'today' : '', c % 7 === 0 ? 'sun' : ''].join(' ')
                    const cell = (
                      <button key={c} type="button" className={cls} style={color ? { '--ev': color } : undefined} onClick={() => openDay(iso)}>
                        {day}
                      </button>
                    )
                    return entry ? <Tooltip key={c} label={entry.name} withArrow openDelay={300}>{cell}</Tooltip> : cell
                  })}
                </div>
              ))
            )}
          </div>
        </Card>

        <Stack gap="md" className="vt-pg-side">
          <Card withBorder p="md">
            <Text className="vt-pg-h" mb={6}>Legend</Text>
            {legend.length === 0 ? (
              <Text size="xs" c="dimmed">No event colours set in the Event master.</Text>
            ) : (
              <Stack gap={4}>
                {legend.map((l) => (
                  <Group key={l.css} gap={8} wrap="nowrap">
                    <span aria-hidden className="vt-pg-swatch" style={{ background: l.css }} />
                    <Text size="xs" truncate>{l.label}</Text>
                  </Group>
                ))}
              </Stack>
            )}
          </Card>

          <Card withBorder p="md" className="vt-pg-datelist">
            <Text className="vt-pg-h" mb={6}>Date / Event Name <span>({events.length})</span></Text>
            <div className="vt-pg-list">
              {events.length === 0 ? (
                <Text size="xs" c="dimmed" p="xs">No special days in this range.</Text>
              ) : (
                <Stack gap={3}>
                  {events.map((e) => {
                    const color = oleColorToCss(e.color)
                    return (
                      <button type="button" key={e.date} className="vt-pg-evrow" onClick={() => openDay(e.date)} title={`Edit ${e.name}`}>
                        {color && <span aria-hidden className="vt-pg-swatch" style={{ background: color }} />}
                        <span className="vt-num" style={{ fontSize: 12, fontWeight: 600 }}>{dayjs(e.date).format('DD-MMM-YYYY')}</span>
                        <span style={{ flex: 1, minWidth: 0 }}>
                          <Text size="xs" truncate>{e.name}</Text>
                        </span>
                      </button>
                    )
                  })}
                </Stack>
              )}
            </div>
            <Button variant="default" size="xs" mt={8} leftSection={<FileSpreadsheet size={14} />} disabled={events.length === 0}
              onClick={() => downloadXls(`Panchanga events ${rangeStart.format('MMM-YYYY')}.xls`, events, [{ label: 'Date', value: (e) => dayjs(e.date).format('DD-MMM-YYYY') }, { label: 'Event Name', key: 'name' }])}>
              Export To Excel
            </Button>
          </Card>
        </Stack>
      </div>

      <Group justify="space-between" align="center" wrap="wrap" gap="md" className="vt-pg-foot">
        <Group gap="sm" align="flex-end" wrap="wrap">
          <Select label="From" data={MONTH_OPTIONS} value={from} onChange={(v) => v && setFrom(v)} w={140} searchable />
          <Select label="To" data={MONTH_OPTIONS} value={to} onChange={(v) => v && setTo(v)} w={140} searchable />
          <Button variant="default" leftSection={<RefreshCw size={15} />} loading={isFetching} onClick={() => refetch()}>Refresh</Button>
        </Group>
        <Text size="sm" fw={600} c="kumkum" className="vt-pg-hint">Click on a day to enter details</Text>
        <Group gap={6} align="flex-end">
          <TextInput label="Search a date" placeholder="26-12-2026" leftSection={<Search size={14} />} value={search} onChange={(e) => setSearch(e.currentTarget.value)} onKeyDown={(e) => e.key === 'Enter' && onSearch()} w={160} />
          <Button variant="default" onClick={onSearch}>Go</Button>
        </Group>
      </Group>

      <Modal opened={Boolean(editDay)} onClose={() => setEditDay(null)} title={editDay ? dayjs(editDay).format('dddd, DD MMMM YYYY') : ''} radius="lg">
        <Stack>
          <Group gap="md" wrap="nowrap" align="flex-start">
            <div className="vt-pg-preview" aria-hidden>
              <PanchangaSymbol name={editNames.find(Boolean) || ''} size={44} />
            </div>
            <Stack gap={6} style={{ flex: 1 }}>
              <Text size="sm" fw={600}>Details for the day</Text>
              <Text size="xs" c="dimmed">Choose from the Event master.{editNames.find(Boolean) ? ` ${symbolFor(editNames.find(Boolean)).label}` : ''}</Text>
              {editNames.map((n, i) => (
                <Group key={i} gap={6} wrap="nowrap">
                  <Select
                    style={{ flex: 1 }}
                    aria-label={`Detail ${i + 1}`}
                    placeholder="Select an event"
                    leftSection={<MoonStar size={16} />}
                    searchable
                    clearable
                    nothingFoundMessage="Not in the Event master"
                    data={Array.from(new Set([...eventNames, ...(n ? [n] : [])]))}
                    value={n || null}
                    onChange={(v) => setEditNames((cur) => cur.map((x, xi) => (xi === i ? v || '' : x)))}
                    data-autofocus={i === 0 ? true : undefined}
                  />
                  {editNames.length > 1 && (
                    <ActionIcon variant="subtle" color="red" aria-label={`Remove detail ${i + 1}`} onClick={() => setEditNames((cur) => cur.filter((_, xi) => xi !== i))}>
                      <X size={16} />
                    </ActionIcon>
                  )}
                </Group>
              ))}
              {editNames.length < 11 && (
                <Button variant="subtle" color="kumkum" size="compact-sm" w="fit-content" leftSection={<Plus size={14} />} onClick={() => setEditNames((cur) => [...cur, ''])}>
                  Add another detail
                </Button>
              )}
            </Stack>
          </Group>
          <Group justify="flex-end" mt="sm">
            <Button variant="default" onClick={() => setEditDay(null)}>Cancel</Button>
            {rights.edit && (
              <Button color="kumkum" loading={saving} onClick={onSaveDay}>{editNames.some(Boolean) ? 'Save' : 'Clear'}</Button>
            )}
          </Group>
        </Stack>
      </Modal>

      <PanchangaImportDialog opened={importOpen} onClose={() => setImportOpen(false)} />
      <RathothsavaDialog opened={rathOpen} onClose={() => setRathOpen(false)} />

      <Modal opened={bulkOpen} onClose={() => setBulkOpen(false)} title="Set many days at once" radius="lg">
        <Stack>
          <DatePickerInput type="range" label="From - To" valueFormat="DD-MMM-YYYY" value={bulkRange} onChange={setBulkRange} allowSingleDateInRange data-autofocus />
          <div>
            <Text size="sm" fw={500} mb={4}>Only on these days</Text>
            <Chip.Group multiple value={bulkDays.map(String)} onChange={(v) => setBulkDays(v.map(Number))}>
              <Group gap={6}>
                {WEEKDAY_LABELS.map((label, i) => (
                  <Chip key={label} value={String(i)} size="xs" color="kumkum" variant="light">{label}</Chip>
                ))}
              </Group>
            </Chip.Group>
            <Text size="xs" c="dimmed" mt={4}>Leave all unticked for every day in the range (all Mondays, all Tuesdays ... when you tick them).</Text>
          </div>
          <Select label="Event / Day Name" placeholder="Select an event" leftSection={<MoonStar size={16} />} searchable clearable nothingFoundMessage="Not in the Event master" data={eventNames} description="Leave empty to clear the details from these days" value={bulkName || null} onChange={(v) => setBulkName(v || '')} />
          <Text size="sm" c="dimmed">{bulkDates.length ? `${bulkDates.length} day${bulkDates.length === 1 ? '' : 's'} will be updated${bulkDates.length >= 400 ? ' (limit reached)' : ''}` : 'Pick a range to see how many days are affected'}</Text>
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setBulkOpen(false)}>Cancel</Button>
            <Button color="kumkum" loading={saving} disabled={!bulkDates.length} onClick={onSaveBulk}>Apply</Button>
          </Group>
        </Stack>
      </Modal>

      <style>{CSS}</style>
    </Stack>
    </>
  )
}

const CSS = `
.vt-pg-page { height:calc(100dvh - 102px); overflow:hidden; }
.vt-pg-head { flex:0 0 auto; }
.vt-pg-foot { flex:0 0 auto; }
.vt-pg-body { flex:1 1 0; min-height:0; display:flex; align-items:stretch; gap:14px; }
.vt-pg-rollwrap { flex:1 1 560px; min-width:0; height:100%; overflow:hidden; }
.vt-pg-roll { overflow:auto; height:100%; }
.vt-pg-rollhead, .vt-pg-rollrow { display:grid; grid-template-columns:84px repeat(var(--pg-cols),minmax(34px,1fr)); }
.vt-pg-rollhead { position:sticky; top:0; z-index:2; background:var(--vt-sandal); border-bottom:1px solid var(--vt-line); }
.vt-pg-rollcorner { position:sticky; left:0; z-index:3; display:flex; align-items:center; padding:8px 10px; font-size:12px; font-weight:700; color:var(--vt-readonly-ink); background:var(--vt-sandal); border-right:1px solid var(--vt-line); }
.vt-pg-rollwd { text-align:center; font-size:11px; font-weight:700; letter-spacing:.04em; color:var(--mantine-color-dimmed); padding:8px 2px; }
.vt-pg-rollwd.sun { color:var(--vt-accent); }
.vt-pg-rowlabel { position:sticky; left:0; z-index:1; display:flex; align-items:center; padding:0 10px; font-size:12.5px; font-weight:700; color:var(--vt-accent); background:var(--vt-surface); border-right:1px solid var(--vt-line); white-space:nowrap; font-family:Marcellus,Georgia,serif; }
.vt-pg-rollrow { border-bottom:1px solid var(--vt-line); }
.vt-pg-rollrow:last-child { border-bottom:none; }
.vt-pg-rollcell { height:34px; border:none; border-right:1px solid var(--vt-line); background:var(--vt-surface); color:inherit; font-size:12.5px; cursor:pointer; display:flex; align-items:center; justify-content:center; }
.vt-pg-rollcell:hover { background:var(--vt-gold-chip); }
.vt-pg-rollcell.sun { background:color-mix(in srgb, var(--vt-accent) 7%, var(--vt-surface)); }
.vt-pg-rollcell.today { box-shadow:inset 0 0 0 2px var(--mantine-color-kumkum-6); font-weight:700; }
.vt-pg-rollcell.has { background:color-mix(in srgb, var(--ev, var(--mantine-color-gold-5)) 55%, var(--vt-surface)); font-weight:700; color:#2B0909; }
.vt-pg-blank { height:34px; border-right:1px solid var(--vt-line); background:var(--vt-surface); opacity:.35; }
.vt-pg-blank.sun { background:color-mix(in srgb, var(--vt-accent) 5%, var(--vt-surface)); }

.vt-pg-side { flex:0 0 300px; min-width:260px; height:100%; overflow-y:auto; overflow-x:hidden; }
.vt-pg-h { font-family:Marcellus,Georgia,serif; font-size:15px; font-weight:700; }
.vt-pg-h span { font-family:inherit; font-weight:400; font-size:12px; color:var(--mantine-color-dimmed); }
.vt-pg-swatch { width:14px; height:14px; border-radius:4px; flex:0 0 auto; box-shadow:0 0 0 1px var(--vt-line); }
.vt-pg-datelist { display:flex; flex-direction:column; min-height:0; }
.vt-pg-datelist .vt-pg-list { flex:1 1 auto; min-height:0; max-height:260px; overflow:auto; }
.vt-pg-evrow { display:flex; align-items:center; gap:8px; width:100%; text-align:left; padding:5px 8px; border:1px solid var(--vt-line); border-radius:8px; background:transparent; cursor:pointer; color:inherit; margin-bottom:3px; }
.vt-pg-evrow:hover { background:var(--vt-gold-chip); }
.vt-pg-preview { flex:0 0 auto; width:60px; height:60px; display:grid; place-items:center; border-radius:16px; background:var(--vt-has-bg); border:1px solid var(--mantine-color-gold-3); }
.vt-pg-foot { padding:10px 14px; border-top:1px solid var(--vt-line); background:var(--vt-surface); border-radius:var(--mantine-radius-lg); }
.vt-pg-foot .vt-pg-hint { align-self:center; }
@media (max-width:900px) {
  .vt-pg-page { height:auto; overflow:visible; }
  .vt-pg-body { flex-wrap:wrap; }
  .vt-pg-rollwrap { height:auto; }
  .vt-pg-roll { max-height:58vh; }
  .vt-pg-side { flex-basis:100%; height:auto; overflow:visible; }
}
`
