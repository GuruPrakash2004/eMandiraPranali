import { useEffect, useMemo, useState } from 'react'
import { Alert, Badge, Button, Group, Loader, NativeSelect, Text } from '@mantine/core'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { RefreshCw, TriangleAlert } from 'lucide-react'
import { useSearchParams } from 'react-router-dom'
import * as api from '../../../api/endpoints/analytics'
import { AreaChart, Bands, Columns, HeatBoard, MakeUp, Quality, Share, Tracks, Waterfall } from './Charts'
import DataTable from './DataTable'
import { monthName } from './format'
import PinVault from './PinVault'
import { TipProvider } from './Tip'
import Wheel from './Wheel'
import Winners from './Winners'
import './analytics.css'

const errText = (e) => e?.response?.data?.detail || e?.message || 'Something went wrong'

/** Counts a plain number up from zero; the final text is always the real value. */
function CountUp({ text, style: ns }) {
  const [shown, setShown] = useState(text)
  useEffect(() => {
    const m = /^(\d[\d,]*)(\.\d+)?(%?)$/.exec(text)
    if (!m || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) { setShown(text); return undefined }
    const target = parseFloat((m[1] + (m[2] || '')).replace(/,/g, '')), digits = m[2] ? m[2].length - 1 : 0
    let start = 0, frame = 0
    const step = (now) => {
      start = start || now
      const t = Math.min(1, (now - start) / 650), v = target * (1 - (1 - t) ** 3)
      setShown(t === 1 ? text : `${v.toLocaleString(ns === 'indian' ? 'en-IN' : 'en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits, useGrouping: m[1].includes(',') })}${m[3]}`)
      if (t < 1) frame = requestAnimationFrame(step)
    }
    frame = requestAnimationFrame(step)
    return () => cancelAnimationFrame(frame)
  }, [text, ns])
  return <>{shown}</>
}

/** Change on the month before, only when the card shows the latest month of its trend and its note does not say. */
function changeChip(c) {
  const t = c.Trend
  if (!t || t.length < 2 || /(up|down|no change|same as) /.test(c.Note || '')) return null
  const last = t[t.length - 1], before = t[t.length - 2]
  if (last.Hidden || before.Hidden || !before.Value || last.Text !== c.Value) return null
  const pct = ((last.Value - before.Value) / Math.abs(before.Value)) * 100
  return <div className="chip">{Math.abs(pct) < 0.05 ? '▬' : pct > 0 ? '▲' : '▼'} {Math.abs(pct).toFixed(1)}% on {before.Label}</div>
}

function Spark({ points, id }) {
  const w = 96, h = 34, max = Math.max(0, ...points.map((p) => p.Value))
  if (points.length < 2 || !max) return null
  const X = (i) => (i / (points.length - 1)) * w, Y = (v) => h - 3 - (v / max) * (h - 7)
  const pts = points.map((p, i) => [X(i), Y(p.Value)])
  const d = pts.map((q, i) => (i ? `L${q.join(',')}` : `M${q.join(',')}`)).join(' ')
  return (
    <svg width={w} height={h} viewBox={`0 0 ${w} ${h}`} className="an-spark" aria-hidden="true">
      <defs><linearGradient id={id} x1="0" y1="0" x2="0" y2="1"><stop offset="0" className="an-fill0" /><stop offset="1" className="an-fill1" /></linearGradient></defs>
      <path d={`${d} L${w},${h} L0,${h} Z`} fill={`url(#${id})`} /><path d={d} className="an-line" />
    </svg>
  )
}

function tableOf(headings, numeric, rows) { return <DataTable headings={headings} numeric={numeric} rows={rows} /> }

/** A chart's numbers as a table (every chart has one). */
function asRows(c) {
  if (c.Kind === 'stacked') {
    const used = c.Series.map((_, i) => i).filter((i) => c.Points.some((p) => p.Parts && Math.abs(p.Parts[i]) > 0.005))
    return tableOf(['Period', ...used.map((i) => c.Series[i]), 'Total'], [...used.map((_, n) => n + 1), used.length + 1],
      c.Points.map((p) => [p.Label, ...used.map((i) => (p.Hidden ? 'hidden' : p.PartTexts ? p.PartTexts[i] : '0')), p.Hidden ? 'hidden' : p.Text]))
  }
  if (c.Style === 'checks') return tableOf(['Group', 'To check', 'Payslips'], [1, 2], c.Points.map((p) => [p.Label, p.Text, String(p.Of_)]))
  const first = c.Style === 'bands' ? 'Band' : c.Style === 'quality' ? 'Detail' : c.Kind === 'columns' || c.Kind === 'line' ? 'Period' : c.Kind === 'waterfall' ? 'Step' : 'Group'
  return tableOf([first, 'Value'], [1], c.Points.map((p) => [p.Label, p.Text]))
}

function ChartPanel({ c, ns, canDrill, drill }) {
  const [asTable, setAsTable] = useState(false)
  let body
  if (c.Kind === 'heat') body = <HeatBoard c={c} drill={drill} style={ns} />
  else if (!c.Points.length) body = <div className="an-none">No data for this selection.</div>
  else if (asTable) body = asRows(c)
  else if (c.Kind === 'line') body = <AreaChart points={c.Points} title={c.Title} style={ns} id={`anFill${c.Title.replace(/\W/g, '')}`} />
  else if (c.Style === 'quality') body = <Quality c={c} style={ns} />
  else if (c.Style === 'bands') body = <Bands c={c} />
  else if (c.Style === 'share') body = <Share c={c} canDrill={canDrill} drill={drill} style={ns} />
  else if (c.Kind === 'stacked') body = <MakeUp c={c} style={ns} />
  else if (c.Kind === 'bars') body = <Tracks c={c} canDrill={canDrill} drill={drill} />
  else if (c.Kind === 'waterfall') body = <Waterfall c={c} style={ns} />
  else body = <Columns c={c} style={ns} />
  const wide = c.Wide || ['heat', 'waterfall', 'line'].includes(c.Kind) || c.Style === 'checks' || c.Style === 'quality'
  return (
    <div className={`an-panel an-in${wide ? ' an-wide' : ''}`}>
      <h3><span>{c.Title}</span>{c.Kind !== 'heat' && <button type="button" className="an-link" onClick={() => setAsTable((v) => !v)}>{asTable ? 'Show as chart' : 'Show as table'}</button>}</h3>
      {body}
      {c.Note && <div className="an-note">{c.Note}</div>}
    </div>
  )
}

function Hero({ card, subtitle, ns }) {
  const [months, setMonths] = useState(12)
  const [asTable, setAsTable] = useState(false)
  const points = card.Trend.slice(-months)
  return (
    <div className="an-panel an-hero an-in">
      <div className="an-herohead">
        <div><h3>{card.TrendTitle}</h3><div className="an-note">{subtitle}</div></div>
        <div className="an-herotools">
          <button type="button" className="an-link" onClick={() => setAsTable((v) => !v)}>{asTable ? 'Show as chart' : 'Show as table'}</button>
          {card.Trend.length > 3 && (
            <div className="an-seg" role="group" aria-label="Months shown">
              {[3, 6, 12].map((n) => <button key={n} type="button" aria-pressed={months === n} onClick={() => setMonths(n)}>{n}M</button>)}
            </div>
          )}
        </div>
      </div>
      {asTable ? tableOf(['Period', 'Value'], [1], points.map((p) => [p.Label, p.Text])) : <AreaChart points={points} title={card.TrendTitle} style={ns} id="anHeroFill" />}
      {card.Trend.some((p) => p.Hidden) && <div className="an-note">× marks a month hidden to protect individuals.</div>}
    </div>
  )
}

/** A table; with locked (encrypted) columns, the confidential-details box above it unlocks them with a PIN. */
function GridPanel({ g, view, filters }) {
  const [shown, setShown] = useState(null)
  const [all, setAll] = useState(false)
  const data = shown || g
  const locked = g.Confidential?.length
  const SHOWN = 5
  return (
    <div className="an-block">
      {locked && g.CanUnlock && <PinVault names={g.Confidential} gridKey={g.Key} view={view} filters={filters} onShow={setShown} />}
      <div className="an-panel">
        <h3>{g.Title}</h3>
        {data.Rows.length
          ? <DataTable headings={data.Columns} numeric={data.Numeric || []} rows={data.Rows} collapsed={data.Rows.length > SHOWN && !all} />
          : <div className="an-none">No records.</div>}
        {data.Rows.length > SHOWN && <button type="button" className="an-link an-showall" onClick={() => setAll((v) => !v)}>{all ? 'Show fewer' : `Show all ${data.Rows.length}`}</button>}
        {locked && !g.CanUnlock && <div className="an-note">{g.Confidential.join(', ')} stay locked: confidential details need extra access.</div>}
        {g.Note && <div className="an-note">{g.Note}</div>}
      </div>
    </div>
  )
}

/** The sheet has no data yet (new or cleared): say what to do, with the transfer button glowing. */
function EmptySheet({ canTransfer }) {
  const [, setParams] = useSearchParams()
  return (
    <div className="an">
      <div className="an-empty">
        <Text fw={700} size="lg">The Google Sheet has no data yet</Text>
        {canTransfer ? (
          <>
            <Text size="sm" c="dimmed">Click the <b>Transfer Data to Google Sheets</b> button to copy this temple&apos;s data to the sheet. The dashboard fills in after the transfer.</Text>
            <Button color="kumkum" size="md" className="an-glow" onClick={() => setParams({ tab: 'transfer' })}>Transfer Data to Google Sheets</Button>
          </>
        ) : (
          <Text size="sm" c="dimmed">Ask the administrator to transfer the data to the Google Sheet.</Text>
        )}
      </div>
    </div>
  )
}

export default function DashboardPanel() {
  const qc = useQueryClient()
  const [q, setQ] = useState({ view: '', filters: {} })
  const [chosenCard, setChosenCard] = useState('')
  const key = ['analytics-screen', q.view, JSON.stringify(q.filters)]
  const { data, error, isFetching, isLoading } = useQuery({ queryKey: key, queryFn: () => api.dashboardScreen({ view: q.view, filters: q.filters, refresh: false }), placeholderData: keepPreviousData, staleTime: 15000 })
  const refresh = useMutation({ mutationFn: () => api.dashboardScreen({ view: q.view, filters: q.filters, refresh: true }), onSuccess: (r) => qc.setQueryData(key, r) })

  // keep the selection the server settled on (a view or filter it had to change)
  useEffect(() => {
    if (!data || data.Error_ || data.Empty) return
    const filters = Object.fromEntries(data.Filters.map((f) => [f.Id, f.Value]))
    if (data.View !== q.view || JSON.stringify(filters) !== JSON.stringify(q.filters)) setQ({ view: data.View, filters })
  }, [data]) // eslint-disable-line react-hooks/exhaustive-deps

  const go = (changes) => setQ((cur) => ({ ...cur, ...changes }))
  const canDrill = (p) => !!(p?.Drill && Object.keys(p.Drill).some((k) => (q.filters[k] || '') !== p.Drill[k]))
  const drill = (d) => { if (!d) return; go({ filters: { ...q.filters, ...d } }); window.scrollTo({ top: 0 }) }
  const reload = () => qc.invalidateQueries({ queryKey: ['analytics-screen'] })

  const r = data
  const ns = r?.NumberStyle || 'indian'
  const trends = useMemo(() => (r?.Cards || []).filter((c) => c.Trend && c.Trend.length > 1), [r])
  const first = trends.find((c) => c.Label === chosenCard) || trends[0] || null

  if (error) return <Alert color="red" icon={<TriangleAlert size={16} />}>The dashboard could not be loaded. {errText(error)}</Alert>
  if (isLoading || !r) return <Group gap="xs"><Loader size="sm" color="kumkum" /><Text size="sm" c="dimmed">Loading...</Text></Group>

  if (r.Empty) return <EmptySheet canTransfer={r.CanTransfer} />

  if (r.Error_) {
    return (
      <div className="an">
        <Alert color="red" icon={<TriangleAlert size={16} />}>{r.Error_}</Alert>
        {(q.view || Object.keys(q.filters).length > 0) && <button type="button" className="an-link" onClick={() => go({ view: '', filters: {} })}>Back to the start</button>}
      </div>
    )
  }

  const chosen = r.Filters.filter((f) => f.Type === 'value' && f.Value)
  const keepUpTo = (n) => { const f = { ...q.filters }; chosen.slice(n).forEach((x) => { f[x.Id] = '' }); go({ filters: f }) }
  const crumbs = [['All', () => keepUpTo(0)], ...chosen.map((f, i) => [`${f.Label}: ${f.Value}`, () => keepUpTo(i + 1)])]

  const sections = new Map()
  r.Charts.filter((c) => !c.InHero).forEach((c) => { const k = c.Heading || ''; if (!sections.has(k)) sections.set(k, []); sections.get(k).push(c) })

  const wheel = r.Wheel
  const selected = wheel?.Selected ? wheel.Points.findIndex((p) => p.Label === wheel.Selected) : -1

  return (
    <TipProvider>
      <div className="an" aria-busy={isFetching}>

        {r.Views.length > 1 && (
          <Group gap="xs" mb="sm" role="tablist" aria-label="Dashboard views">
            {r.Views.map((v) => <Button key={v.Key} role="tab" aria-selected={v.Key === r.View} size="xs" radius="xl" color="kumkum" variant={v.Key === r.View ? 'filled' : 'light'} onClick={() => go({ view: v.Key })}>{v.Name}</Button>)}
          </Group>
        )}

        {(r.Filters.some((f) => f.Options.length) || r.CanRefresh) && (
          <div className="an-filters">
            {r.Filters.filter((f) => f.Options.length).map((f) => (
              <NativeSelect key={f.Id} size="xs" label={f.Label} value={f.Value}
                data={[{ value: '', label: f.Type === 'month' ? 'All months' : 'All' }, ...f.Options.map((o) => ({ value: o[0], label: f.Type === 'month' ? monthName(o[0]) : o[1] }))]}
                onChange={(e) => go({ filters: { ...q.filters, [f.Id]: e.currentTarget.value } })} />
            ))}
            {r.CanRefresh && <Button size="xs" variant="light" color="kumkum" leftSection={<RefreshCw size={13} aria-hidden />} loading={refresh.isPending} title="Read the Google Sheet again now" onClick={() => refresh.mutate()}>Refresh</Button>}
          </div>
        )}

        {chosen.length > 0 && (
          <nav className="an-crumbs" aria-label="Where you are">
            {crumbs.map(([text, act], i) => (
              <span key={text}>{i > 0 && <span> › </span>}{i < crumbs.length - 1 ? <button type="button" className="an-link" onClick={act}>{text}</button> : <b>{text}</b>}</span>
            ))}
          </nav>
        )}

        <Group justify="space-between" align="flex-end" mb="sm" wrap="wrap">
          <div><Text fw={700} size="lg" style={{ fontFamily: 'Marcellus, Georgia, serif' }}>{r.Title}</Text><Text size="sm" c="dimmed">{r.Subtitle}</Text></div>
          {r.AsOf && <Badge variant="light" color="gray">Data as of {r.AsOf}</Badge>}
        </Group>

        {r.Warnings.map((w) => <Alert key={w} color="yellow" icon={<TriangleAlert size={16} />} mb="xs" py={6}>{w}</Alert>)}

        <div style={{ opacity: isFetching ? 0.6 : 1, transition: 'opacity .2s' }}>
          {r.Winners?.length > 0 && <Winners list={r.Winners} />}
          {r.Summary?.length > 0 && (
            <div className="an-panel an-in an-block"><h3>What stands out</h3><ul className="an-summarylist">{r.Summary.map((s) => <li key={s}>{s}</li>)}</ul></div>
          )}

          {r.Cards.length > 0 && (
            <div className="an-cards">
              {r.Cards.map((c, i) => {
                const linked = trends.includes(c)
                const Tag = linked ? 'button' : 'div'
                return (
                  <Tag key={c.Label} className="an-card an-in" style={{ animationDelay: `${i * 40}ms` }} type={linked ? 'button' : undefined}
                    aria-pressed={linked ? first === c : undefined} title={linked ? `Show the trend: ${c.TrendTitle}` : undefined} onClick={linked ? () => setChosenCard(c.Label) : undefined}>
                    <div className="l">{c.Label}</div>
                    <div className="v"><CountUp text={c.Value} style={ns} /></div>
                    {changeChip(c)}
                    <div className="s">{c.Note || ' '}</div>
                    {linked && <Spark points={c.Trend} id={`anSpark${i}`} />}
                  </Tag>
                )
              })}
            </div>
          )}

          {(first || wheel) && (
            <div className={`an-top${first && wheel ? ' two' : ''}`}>
              {first && <Hero key={first.Label} card={first} subtitle={r.Subtitle} ns={ns} />}
              {wheel && (
                <div className="an-panel an-wheelpanel an-in">
                  <h3 style={{ justifyContent: 'center' }}>{wheel.Title}</h3>
                  <div className="an-note">{wheel.Note}</div>
                  <Wheel points={wheel.Points} selected={selected} label={wheel.Title} canPick={(i) => !!wheel.Points[i].Drill}
                    onPick={(i) => {
                      const d = wheel.Points[i].Drill
                      if (i === selected) { const f = { ...q.filters }; Object.keys(d).forEach((k) => { f[k] = '' }); go({ filters: f }) } else drill(d)
                    }} />
                  <div className="an-note">{selected >= 0 ? 'Select the lit wedge again to show them all.' : 'Select a wedge to show only that one.'}</div>
                </div>
              )}
            </div>
          )}

          {[...sections].map(([heading, list]) => (
            <div key={heading}>
              {heading && <h2 className="an-section">{heading}</h2>}
              <div className="an-charts">{list.map((c) => <ChartPanel key={c.Title} c={c} ns={ns} canDrill={canDrill} drill={drill} />)}</div>
            </div>
          ))}

          {r.Grids.map((g) => <GridPanel key={g.Key} g={g} view={q.view} filters={q.filters} />)}
          {r.Notes.map((n) => <div key={n} className="an-note">{n}</div>)}
          {!r.Cards.length && !r.Charts.length && !r.Grids.length && <div className="an-none">Nothing to show for this selection.</div>}
        </div>
      </div>
    </TipProvider>
  )
}

