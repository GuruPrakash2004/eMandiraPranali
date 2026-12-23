import { useEffect, useMemo, useState } from 'react'
import { ActionIcon, Button, Chip, Group, Modal, Select, Stack, Text, TextInput } from '@mantine/core'
import { DateInput } from '../../components/ui/AppDates'
import { notifications } from '@mantine/notifications'
import { useQuery } from '@tanstack/react-query'
import { Check, Plus, X } from 'lucide-react'
import dayjs from 'dayjs'
import * as panchangaApi from '../../api/endpoints/panchanga'
import { isoDate } from '../../utils/format'

import { PanchangaSymbol } from '../panchanga/symbols'

const SU_FIRST = ['Su', 'Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa']
const DAY_FLAGS = [['mon', 'All Mondays', 1], ['tue', 'All Tuesdays', 2], ['wed', 'All Wednesdays', 3], ['thu', 'All Thursdays', 4], ['fri', 'All Fridays', 5], ['sat', 'All Saturdays', 6], ['sun', 'All Sundays', 0]]
const ASSORTED = 'Assorted Dates'
const fmt = (iso) => dayjs(iso).format('DD/MM/YYYY')
const fmtShort = (iso) => dayjs(iso).format('DD/MM/YY')

/**
 * Multiple Seva Dates Selection (legacy frmUtlGSevaDates), opened from the seva entry's date selection button.
 * One popup, no page scrolling: left the month calendar (compact, Panchanga days carry their temple symbol, click a day
 * to add or remove it); right the chosen dates with remarks and Date Text, the Panchanga events of the month you are on,
 * and the tools (date range with weekday ticks, next month / year, days / weeks, dates having a Panchanga detail).
 * OK hands the dates and the Date Text back to the entry.
 */
export default function SevaDatesDialog({ opened, onClose, dates, dateText, onApply }) {
  const today = dayjs().startOf('day')
  const [list, setList] = useState([])
  const [text, setText] = useState('')
  const [year, setYear] = useState(today.year())
  const [sel, setSel] = useState(null)
  const [monthOf, setMonthOf] = useState(today.format('YYYY-MM'))
  const [from, setFrom] = useState(today.toDate())
  const [to, setTo] = useState(today.endOf('month').toDate())
  const [flags, setFlags] = useState({ days: false, mon: false, tue: false, wed: false, thu: false, fri: false, sat: false, sun: false })
  const [nos, setNos] = useState('')
  const [detail, setDetail] = useState(null)

  useEffect(() => {
    if (!opened) return
    // starts empty: only the dates picked in this dialog are listed (OK replaces the entry's dates with them)
    setList([])
    setText('')
    setYear(today.year())
    setSel(null)
    setMonthOf(today.format('YYYY-MM'))
    setFrom(today.toDate())
    setTo(today.endOf('month').toDate())
    setFlags({ days: false, mon: false, tue: false, wed: false, thu: false, fri: false, sat: false, sun: false })
    setNos('')
    setDetail(null)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [opened])

  // Panchanga of the whole year on the calendar, straight from MstPanch (+ the event colours of MstEvent)
  const { data: events = [], refetch: refetchEvents } = useQuery({
    queryKey: ['panchanga', 'year', year],
    queryFn: () => panchangaApi.listPanchanga(`${year}-01-01`, `${year}-12-31`),
    enabled: opened,
    staleTime: 60_000,
    refetchOnWindowFocus: true,
  })
  const eventOf = useMemo(() => Object.fromEntries(events.filter((e) => e.name).map((e) => [e.date, e])), [events])
  const monthEvents = events.filter((e) => e.name && e.date.startsWith(monthOf))

  // the year grid starts at the current month in the current year, January otherwise
  const months = useMemo(() => {
    const start = year === today.year() ? today.month() : 0
    return Array.from({ length: 12 - start }, (_, i) => dayjs(new Date(year, start + i, 1)))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [year])

  const have = new Set(list.map((d) => d.perform_date))

  // the one gate every "add a date" path goes through (calendar click, Panchanga list, range/days/weeks tools): a date
  // before today is never added, whichever way it was picked
  function addMany(isoList, newText) {
    const notPast = isoList.filter((iso) => !dayjs(iso).isBefore(today, 'day'))
    if (notPast.length < isoList.length) notifications.show({ message: `Date${isoList.length - notPast.length === 1 ? '' : 's'} before today cannot be selected`, color: 'red' })
    const fresh = notPast.filter((iso, i) => !have.has(iso) && notPast.indexOf(iso) === i)
    if (fresh.length < notPast.length) notifications.show({ message: 'Dates already in the list were skipped', color: 'yellow' })
    setList((l) => [...l, ...fresh.map((iso) => ({ perform_date: iso, remarks: '' }))])
    if (newText !== undefined) setText(newText)
    return fresh.length
  }
  function replaceAll(isoList, newText) {
    const notPast = isoList.filter((iso) => !dayjs(iso).isBefore(today, 'day'))
    if (notPast.length < isoList.length) notifications.show({ message: `Date${isoList.length - notPast.length === 1 ? '' : 's'} before today cannot be selected`, color: 'red' })
    setList(notPast.map((iso) => ({ perform_date: iso, remarks: '' })))
    setText(newText)
    setSel(null)
  }
  const lastIso = () => list[list.length - 1]?.perform_date

  // click a day to add it, click again to take it out (the EXE added on double-click)
  function toggleDay(iso) {
    if (have.has(iso)) {
      setList((l) => l.filter((d) => d.perform_date !== iso))
      setText(ASSORTED)
      setSel(null)
    } else {
      addMany([iso], ASSORTED)
    }
  }
  function onApplyRange() {
    if (dayjs(to).isBefore(dayjs(from), 'day')) return notifications.show({ message: 'Invalid date Range!', color: 'red' })
    const f = dayjs(from).startOf('day')
    const t = dayjs(to).startOf('day')
    let label = `${f.format('DD/MM/YY')} - ${t.format('DD/MM/YY')}`
    for (const [k, , dow] of [['days', '', -1], ...DAY_FLAGS]) {
      if (flags[k]) label += ` [All ${k === 'days' ? 'Days' : ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'][dow]}]`
    }
    const out = []
    for (let d = f; !d.isAfter(t, 'day') && out.length < 1000; d = d.add(1, 'day')) {
      if (flags.days || DAY_FLAGS.some(([k, , dow]) => flags[k] && d.day() === dow)) out.push(d.format('YYYY-MM-DD'))
    }
    replaceAll(out, label)
  }
  function toggleFlag(k, v) {
    setFlags((cur) => (k === 'days' ? (v ? { days: true, mon: false, tue: false, wed: false, thu: false, fri: false, sat: false, sun: false } : { ...cur, days: false }) : { ...cur, [k]: v, days: v ? false : cur.days }))
  }
  function addNext(unit) {
    const last = lastIso()
    if (!last) return notifications.show({ message: 'Please select at least One Date...', color: 'yellow' })
    addMany([dayjs(last).add(1, unit).format('YYYY-MM-DD')])
  }
  function addDays() {
    const n = Number(nos)
    if (!(n > 0)) return notifications.show({ message: 'Please enter the number of days to add!', color: 'yellow' })
    const start = lastIso() || today.format('YYYY-MM-DD')
    const out = Array.from({ length: n }, (_, i) => dayjs(start).add(i, 'day').format('YYYY-MM-DD'))
    replaceAll(out, `${fmtShort(start)} - ${fmtShort(out[out.length - 1])}`)
  }
  function addWeeks() {
    const n = Number(nos)
    if (!(n > 0)) return notifications.show({ message: 'Please enter the number of Weeks to add!', color: 'yellow' })
    const start = lastIso()
    if (!start) return notifications.show({ message: 'Please select at least one date to Start....', color: 'red' })
    const out = Array.from({ length: n }, (_, i) => dayjs(start).add(i * 7, 'day').format('YYYY-MM-DD'))
    replaceAll(out, `${fmtShort(start)} to ${fmtShort(out[out.length - 1])} - ${dayjs(out[out.length - 1]).format('ddd')}`)
  }

  // "Select Dates Having Details": the Panchanga names inside From - To, and every date with that name
  const { data: rangeEvents = [] } = useQuery({
    queryKey: ['panchanga', 'range', isoDate(from), isoDate(to)],
    queryFn: () => panchangaApi.listPanchanga(isoDate(from), isoDate(to)),
    enabled: opened && Boolean(from && to) && !dayjs(to).isBefore(dayjs(from), 'day'),
    staleTime: 60_000,
  })
  const names = [...new Set(rangeEvents.filter((e) => e.name).map((e) => e.name))]
  async function selectDetailFromToday() {
    if (!detail) return notifications.show({ message: 'Please select the detals from the drop down given...', color: 'yellow' })
    const rows = await panchangaApi.listPanchanga(today.format('YYYY-MM-DD'), today.add(5, 'year').format('YYYY-MM-DD'))
    addMany(rows.filter((r) => r.name === detail).map((r) => r.date), ASSORTED)
  }
  function addDaysWithDetail() {
    if (!detail) return notifications.show({ message: 'Please enter the detail text!', color: 'yellow' })
    const rows = rangeEvents.filter((r) => r.name === detail).map((r) => r.date)
    const fresh = rows.filter((iso) => !have.has(iso))
    if (fresh.length) addMany(fresh, detail)
  }

  function replaceRest() {
    if (sel === null) return
    const value = list[sel]?.remarks || ''
    setList((l) => l.map((d, i) => (i >= sel ? { ...d, remarks: value } : d)))
  }
  function ok() {
    if (list.length === 0) return notifications.show({ message: 'Please add at least one date!!', color: 'red' })
    for (let i = 0; i < list.length; i++) {
      if (!list[i].perform_date) continue
      if (dayjs(list[i].perform_date).isBefore(today, 'day')) return notifications.show({ message: `Date cannot be Less than ${today.format('DD/MM/YYYY')}`, color: 'red' })
      if (list.findIndex((d) => d.perform_date === list[i].perform_date) !== i) return notifications.show({ message: `Duplicate date ${fmt(list[i].perform_date)}`, color: 'red' })
    }
    const finalText = text === ASSORTED ? list.map((d) => `${fmt(d.perform_date)};`).join('').slice(0, 250) : text
    onApply({ dates: [...list].sort((a, b) => a.perform_date.localeCompare(b.perform_date)), daysText: finalText })
    onClose()
  }

  const todayIso = today.format('YYYY-MM-DD')

  // a day on the calendar: Panchanga days get a marked border around the cell (the number itself must always stay
  // fully readable, so the symbol never shares the cell with it - see SevaDatesDialog's December-2 bug report)
  function dayCell(iso, m) {
    const ev = eventOf[iso]
    const chosen = have.has(iso)
    const isToday = iso === todayIso
    const past = dayjs(iso).isBefore(today, 'day')
    const sun = dayjs(iso).day() === 0
    return (
      <button
        key={iso}
        type="button"
        className={`vt-sd-day${chosen ? ' on' : ''}${isToday ? ' today' : ''}${sun ? ' sun' : ''}${past ? ' past' : ''}${ev ? ' pan' : ''}`}
        title={past ? `${dayjs(iso).format('DD MMM YYYY')}: past date, cannot be selected` : ev ? `${dayjs(iso).format('DD MMM YYYY')}: ${ev.name}` : dayjs(iso).format('DD MMM YYYY')}
        aria-label={`${dayjs(iso).format('dddd, D MMMM YYYY')}${ev ? `, ${ev.name}` : ''}${chosen ? ', selected' : ''}`}
        aria-pressed={chosen}
        disabled={past}
        onMouseEnter={() => setMonthOf(m.format('YYYY-MM'))}
        onClick={() => { setMonthOf(m.format('YYYY-MM')); toggleDay(iso) }}
      >
        <span className="vt-num">{dayjs(iso).date()}</span>
      </button>
    )
  }

  return (
    <Modal opened={opened} onClose={onClose} size="min(1180px, 98vw)" radius="lg" padding={0} withCloseButton={false} centered
      // a fixed-height popup, not an auto-height one: height (not just maxHeight) forces it to always use the full
      // window so the calendar gets real room instead of shrinking to whatever its content would otherwise need
      styles={{
        content: { height: 'calc(100dvh - 24px)', maxHeight: 'calc(100dvh - 24px)', display: 'flex', flexDirection: 'column', overflow: 'hidden' },
        body: { background: 'var(--vt-surface)', flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column' },
      }}>
      <div className="vt-sd">
        <header className="vt-sd-head">
          <div>
            <Text className="vt-sd-title">Multiple Seva Dates Selection</Text>
            <Text size="xs" c="#E9D2B8">Click a day to add or remove it. Days with a symbol are Panchanga days.</Text>
          </div>
          <Group gap={6} wrap="nowrap">
            <Button size="compact-sm" variant="default" aria-label="Previous year" onClick={() => setYear((y) => y - 1)}>{'<<'}</Button>
            <TextInput aria-label="Year" w={78} value={year} onChange={(e) => { const v = Number(e.currentTarget.value); if (v > 1900 && v < 2200) setYear(v) }} styles={{ input: { textAlign: 'center', fontWeight: 700 } }} />
            <Button size="compact-sm" variant="default" aria-label="Next year" onClick={() => setYear((y) => y + 1)}>{'>>'}</Button>
            <ActionIcon variant="subtle" color="gold" size="lg" aria-label="Close" onClick={onClose}><X size={20} color="#F4E1A6" /></ActionIcon>
          </Group>
        </header>

        <div className="vt-sd-body">
          {/* chosen dates: full height, on the left */}
          <section className="vt-sd-card vt-sd-chosen">
            <Group justify="space-between" mb={4} wrap="nowrap">
              <Text className="vt-sd-h">Selected dates <span>({list.length})</span></Text>
              <Group gap={4} wrap="nowrap">
                <Button size="compact-xs" variant="subtle" color="red" onClick={() => { setList([]); setText(''); setSel(null) }}>Clear All</Button>
                <Button size="compact-xs" variant="subtle" color="kumkum" disabled={sel === null} onClick={replaceRest}>Replace Rest</Button>
              </Group>
            </Group>
            <TextInput size="xs" label="Date Text" description="Printed on the receipt" value={text} maxLength={250} onChange={(e) => setText(e.currentTarget.value)} mb={4} />
            <div className="vt-sd-list">
              {list.length === 0 ? <Text size="sm" c="dimmed" p="xs">No dates yet. Click a day on the calendar or use the tools.</Text> : (
                <Stack gap={8}>
                  {list.map((d, i) => (
                    <div key={i} className={`vt-sd-row${sel === i ? ' sel' : ''}`} onClick={() => setSel(i)}>
                      <span className="vt-sd-no">{i + 1}</span>
                      <DateInput size="xs" aria-label={`Date ${i + 1}`} valueFormat="DD/MM/YYYY" w={112} minDate={today.toDate()} value={d.perform_date ? dayjs(d.perform_date).toDate() : null} onChange={(v) => { if (!v) return; if (dayjs(v).isBefore(today, 'day')) return notifications.show({ message: 'Date cannot be before today', color: 'red' }); setList((l) => l.map((x, xi) => (xi === i ? { ...x, perform_date: isoDate(v) } : x))); setText(ASSORTED) }} />
                      <span className="vt-sd-rowsym">{eventOf[d.perform_date] ? <PanchangaSymbol name={eventOf[d.perform_date].names?.[0] || eventOf[d.perform_date].name} size={18} /> : null}</span>
                      <TextInput size="xs" aria-label={`Remarks ${i + 1}`} placeholder="Remarks" style={{ flex: 1, minWidth: 0 }} value={d.remarks} onFocus={() => setSel(i)} onChange={(e) => { const v = e.currentTarget.value; setList((l) => l.map((x, xi) => (xi === i ? { ...x, remarks: v } : x))) }} />
                      <ActionIcon variant="subtle" color="red" size="sm" aria-label={`Remove date ${i + 1}`} onClick={(e) => { e.stopPropagation(); setList((l) => l.filter((_, xi) => xi !== i)); setText(ASSORTED); setSel(null) }}><X size={14} /></ActionIcon>
                    </div>
                  ))}
                </Stack>
              )}
            </div>
          </section>

          <div className="vt-sd-right">
          {/* calendar */}
          <div className="vt-sd-cal">
            <div className="vt-sd-months">
              {months.map((m) => {
                const lead = m.day()
                const dim = m.daysInMonth()
                return (
                  <section key={m.format('YYYY-MM')} className={`vt-sd-month${monthOf === m.format('YYYY-MM') ? ' cur' : ''}`} aria-label={m.format('MMMM YYYY')}>
                    <div className="vt-sd-mtitle">{m.format('MMMM')} <span>{m.format('YYYY')}</span></div>
                    <div className="vt-sd-grid">
                      {SU_FIRST.map((w) => <span key={w} className="vt-sd-wd">{w}</span>)}
                      {Array.from({ length: lead }, (_, i) => <span key={`b${i}`} />)}
                      {Array.from({ length: dim }, (_, i) => dayCell(m.date(i + 1).format('YYYY-MM-DD'), m))}
                    </div>
                  </section>
                )
              })}
            </div>
          </div>

          <div className="vt-sd-side">
            {/* panchanga of the month */}
            <section className="vt-sd-card vt-sd-pan">
              <Group justify="space-between" mb={3} wrap="nowrap">
                <Text className="vt-sd-h">Panchanga <span>{dayjs(`${monthOf}-01`).format('MMMM YYYY')}</span></Text>
                <Button size="compact-xs" variant="light" color="kumkum" leftSection={<Plus size={11} />} onClick={() => { window.open('/panchanga', '_blank'); notifications.show({ message: 'Add the Panchanga day in the new tab, then come back: the calendar refreshes by itself.', color: 'teal' }); setTimeout(refetchEvents, 1000) }}>Panchanga</Button>
              </Group>
              <div className="vt-sd-list">
                {monthEvents.length === 0 ? <Text size="xs" c="dimmed" p="xs">No Panchanga days this month.</Text> : (
                  <Stack gap={3}>
                    {monthEvents.map((e) => (
                      <button type="button" key={e.date} className={`vt-sd-ev${have.has(e.date) ? ' on' : ''}`} onClick={() => toggleDay(e.date, true)} title="Click to add or remove this date">
                        <PanchangaSymbol name={e.names?.[0] || e.name} size={20} />
                        <span className="vt-sd-evt"><b>{e.name}</b><em>{dayjs(e.date).format('ddd, DD MMM YYYY')}</em></span>
                      </button>
                    ))}
                  </Stack>
                )}
              </div>
            </section>

            {/* tools */}
            <section className="vt-sd-card vt-sd-tools">
              <Text className="vt-sd-h" mb={3}>Add dates</Text>
              <Group align="flex-end" gap={5} wrap="nowrap">
                <DateInput size="xs" label="From" valueFormat="DD/MM/YYYY" minDate={today.toDate()} value={from} onChange={(v) => v && setFrom(v)} w={110} />
                <DateInput size="xs" label="To" valueFormat="DD/MM/YYYY" minDate={today.toDate()} value={to} onChange={(v) => v && setTo(v)} w={110} />
                <Button size="compact-xs" color="kumkum" onClick={onApplyRange}>Apply</Button>
              </Group>
              <Group gap={3} mt={4} wrap="wrap">
                <Chip.Group multiple value={['days', ...DAY_FLAGS.map(([k]) => k)].filter((k) => flags[k])} onChange={(vals) => { const next = new Set(vals); const had = new Set(['days', ...DAY_FLAGS.map(([k]) => k)].filter((k) => flags[k])); const added = [...next].find((k) => !had.has(k)); const removed = [...had].find((k) => !next.has(k)); if (added) toggleFlag(added, true); else if (removed) toggleFlag(removed, false) }}>
                  <Chip value="days" size="xs" color="kumkum" variant="light">All Days</Chip>
                  {DAY_FLAGS.map(([k, label]) => <Chip key={k} value={k} size="xs" color="kumkum" variant="light">{label.replace('All ', '')}</Chip>)}
                </Chip.Group>
              </Group>
              <Group gap={5} mt={4} wrap="wrap">
                <Button size="compact-xs" variant="default" onClick={() => addNext('month')}>Add Next Month Date</Button>
                <Button size="compact-xs" variant="default" onClick={() => addNext('year')}>Add Next Year Date</Button>
              </Group>
              <Group gap={5} mt={4} align="flex-end" wrap="nowrap">
                <TextInput size="xs" label="No Of Days" w={64} value={nos} onChange={(e) => setNos(e.currentTarget.value.replace(/\D/g, ''))} />
                <Button size="compact-xs" variant="default" onClick={addDays}>{nos ? `Add ${nos} Day(s)` : 'Add Days'}</Button>
                <Button size="compact-xs" variant="default" onClick={addWeeks}>{nos ? `Add ${nos} Week(s)` : 'Add Weeks'}</Button>
              </Group>
              <Select size="xs" mt={4} label="Dates having details" aria-label="Panchanga detail" searchable clearable data={names} value={detail} onChange={setDetail} placeholder="Within From - To" />
              <Group gap={5} mt={4} wrap="wrap">
                <Button size="compact-xs" variant="default" onClick={selectDetailFromToday}>Select Dates Having Details</Button>
                <Button size="compact-xs" variant="default" onClick={addDaysWithDetail}>Add Days (with above Dtl)</Button>
              </Group>
            </section>
          </div>
          </div>
        </div>

        <footer className="vt-sd-foot">
          <Text size="xs" c="dimmed">{list.length} date{list.length === 1 ? '' : 's'} selected</Text>
          <Group>
            <Button variant="default" leftSection={<X size={16} />} onClick={onClose}>Close</Button>
            <Button color="green" leftSection={<Check size={16} />} onClick={ok}>OK</Button>
          </Group>
        </footer>
      </div>
      <style>{CSS}</style>
    </Modal>
  )
}

const CSS = `
.vt-sd { display:flex; flex-direction:column; flex:1; min-height:0; }
.vt-sd-head { flex:0 0 auto; display:flex; justify-content:space-between; align-items:center; gap:12px; padding:10px 16px; background:linear-gradient(160deg,var(--vt-g1),var(--vt-g3)); color:#FBF6EC; border-radius:var(--mantine-radius-lg) var(--mantine-radius-lg) 0 0; flex-wrap:wrap; }
.vt-sd-title { font-family:Marcellus,Georgia,serif; font-size:18px; color:#F4E1A6; }
.vt-sd-body { flex:1 1 auto; min-height:0; display:flex; flex-direction:row; gap:10px; padding:10px 14px; overflow:hidden; }
.vt-sd-chosen { flex:0 0 360px; width:360px; }
.vt-sd-right { flex:1 1 0; min-width:0; min-height:0; display:flex; flex-direction:column; gap:10px; }
.vt-sd-cal { flex:1 1 0; min-height:120px; min-width:0; overflow-x:auto; overflow-y:hidden; border:1px solid var(--vt-line); border-radius:12px; background:var(--vt-sandal); display:flex; flex-direction:column; }
.vt-sd-months { flex:1 1 0; min-height:0; display:flex; flex-wrap:nowrap; gap:14px; padding:12px; align-items:stretch; }
.vt-sd-month { flex:0 0 240px; width:240px; height:100%; align-self:stretch; min-height:0; overflow:hidden; background:var(--vt-surface); border:1px solid var(--vt-line); border-radius:10px; padding:8px 9px 10px; display:flex; flex-direction:column; transition:box-shadow .15s ease,border-color .15s ease; }
.vt-sd-month.cur { border-color:var(--vt-accent); box-shadow:0 0 0 1px var(--vt-accent) inset; }
.vt-sd-mtitle { flex:0 0 auto; font-family:Marcellus,Georgia,serif; font-size:15px; color:var(--vt-accent); text-transform:uppercase; letter-spacing:.5px; margin-bottom:6px; }
.vt-sd-mtitle span { color:var(--mantine-color-dimmed); font-size:12px; }
.vt-sd-grid { flex:1 1 0; min-height:0; display:grid; grid-template-columns:repeat(7,1fr); grid-auto-rows:minmax(0,1fr); gap:4px 6px; }
.vt-sd-wd { text-align:center; font-size:11px; font-weight:600; color:var(--mantine-color-dimmed); padding-bottom:2px; }
.vt-sd-day { position:relative; width:100%; height:100%; min-height:0; min-width:0; border:1px solid transparent; border-radius:7px; background:transparent; color:inherit; font-size:13px; cursor:pointer; display:flex; align-items:center; justify-content:center; line-height:1; padding:0; overflow:hidden; }
.vt-sd-day:hover { background:var(--vt-gold-chip); border-color:var(--vt-line); }
.vt-sd-day:disabled { cursor:not-allowed; }
.vt-sd-day:disabled:hover { background:transparent; border-color:transparent; }
.vt-sd-day.sun { color:var(--mantine-color-kumkum-7); font-weight:700; }
.vt-sd-day.past { opacity:.45; }
.vt-sd-day.today { border-color:var(--mantine-color-gold-5); background:var(--mantine-color-gold-1); font-weight:700; color:#2B0909; }
.vt-sd-day.on { background:var(--mantine-color-kumkum-7); color:#FBF6EC; border-color:var(--mantine-color-kumkum-7); font-weight:700; opacity:1; }
.vt-sd-day.pan { box-shadow:inset 0 0 0 1.5px var(--vt-accent); }
.vt-sd-day.pan.today { box-shadow:inset 0 0 0 1.5px var(--vt-accent), inset 0 0 0 3px var(--mantine-color-gold-5); }
.vt-sd-day.pan.on { box-shadow:inset 0 0 0 1.5px var(--mantine-color-gold-5); }
.vt-sd-side { flex:0 0 auto; height:300px; min-width:0; display:grid; grid-template-columns:minmax(0,1fr) minmax(0,1.2fr); gap:8px; --mantine-font-size-xs: 11px; font-size:11px; }
.vt-sd-card { border:1px solid var(--vt-line); border-radius:10px; padding:6px 8px; background:var(--vt-surface); min-width:0; overflow-y:auto; overflow-x:hidden; display:flex; flex-direction:column; }
.vt-sd-list { flex:1 1 0; min-height:70px; overflow:auto; }
.vt-sd-h { font-family:Marcellus,Georgia,serif; font-size:13px; font-weight:700; }
.vt-sd-side label { font-size:10px !important; margin-bottom:1px !important; }
.vt-sd-side input, .vt-sd-side button { font-size:11px !important; }
.vt-sd-side .mantine-Chip-label { padding-inline:7px; height:22px; }
.vt-sd-side [data-size="compact-xs"] { height:22px; padding-inline:6px; }
.vt-sd-h span { font-family:inherit; font-weight:400; font-size:12px; color:var(--mantine-color-dimmed); }
.vt-sd-row { display:flex; align-items:center; gap:8px; padding:6px 8px; border-radius:10px; border:1px solid var(--vt-line); background:var(--vt-surface); }
.vt-sd-row:hover { background:var(--vt-gold-chip); }
.vt-sd-row.sel { background:var(--vt-gold-chip); border-color:var(--vt-accent); }
.vt-sd-no { min-width:22px; height:22px; border-radius:50%; display:grid; place-items:center; font-size:11px; font-weight:700; background:var(--mantine-color-kumkum-7); color:#FBF6EC; flex:0 0 auto; }
.vt-sd-rowsym { width:20px; display:grid; place-items:center; flex:0 0 auto; }
.vt-sd-ev { display:flex; align-items:center; gap:8px; width:100%; text-align:left; padding:4px 8px; border:1px solid var(--vt-line); border-radius:10px; background:transparent; cursor:pointer; color:inherit; }
.vt-sd-ev:hover { background:var(--vt-gold-chip); }
.vt-sd-ev.on { background:var(--vt-gold-chip); border-color:var(--vt-accent); }
.vt-sd-evt { display:flex; flex-direction:column; min-width:0; }
.vt-sd-evt b { font-size:12px; }
.vt-sd-evt em { font-size:11px; font-style:normal; color:var(--mantine-color-dimmed); }
.vt-sd-foot { flex:0 0 auto; display:flex; justify-content:space-between; align-items:center; padding:8px 16px; border-top:1px solid var(--vt-line); background:var(--vt-surface); border-radius:0 0 var(--mantine-radius-lg) var(--mantine-radius-lg); }
@media (max-width: 1000px) {
  .vt-sd-body { flex-direction:column; overflow:auto; }
  .vt-sd-chosen { flex:0 0 auto; width:auto; }
  .vt-sd-month { flex-basis:210px; width:210px; }
  .vt-sd-side { grid-template-columns:1fr; flex:none; }
  .vt-sd-card { min-height:auto; overflow:visible; }
  .vt-sd-list { flex:none; max-height:220px; }
}
`
