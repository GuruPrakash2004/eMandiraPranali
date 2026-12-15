import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { HIDDEN, closeMax, compact, number, percent, runs, smooth, niceMax } from './format'
import { useHover, useTip } from './Tip'

/* The chart drawings of the Seva Analytics dashboard. They draw only what the server sent (a "chart" from the screen JSON). */

const Hov = ({ label, value, className, children, style }) => <div className={className} style={style} {...useHover(label, value)}>{children}</div>

// ------------------------------------------------------------------ area / line (with optional forecast)
export function AreaChart({ points, title, style: ns, id = 'anFill' }) {
  const wrapRef = useRef(null)
  const [width, setWidth] = useState(0)
  const [at, setAt] = useState(-1)
  const { show, hide } = useTip()
  useLayoutEffect(() => {
    const el = wrapRef.current
    if (!el) return undefined
    const ro = new ResizeObserver(() => { const w = Math.floor(el.clientWidth); if (w > 0) setWidth(w) })
    ro.observe(el)
    return () => ro.disconnect()
  }, [])
  useEffect(() => () => hide(), [hide])

  const H = 340, left = 46, right = 14, top = 14, bottom = 26, n = points.length
  const topV = niceMax(Math.max(0, ...points.map((p) => (p.High !== undefined ? p.High : p.Value))))
  const max = points.every((p) => Number.isInteger(p.Value)) ? Math.ceil(topV / 4) * 4 : topV
  const inner = Math.max(10, width - left - right), tall = H - top - bottom
  const X = (i) => left + (n === 1 ? inner / 2 : (i / (n - 1)) * inner)
  const Y = (v) => top + tall - (v / max) * tall

  const firstForecast = points.findIndex((p) => p.Forecast)
  const real = firstForecast < 0 ? n - 1 : firstForecast - 1
  const end = points[real]

  function point(i, svg) {
    const k = Math.max(0, Math.min(n - 1, i))
    setAt(k)
    const p = points[k]
    const box = svg.getBoundingClientRect()
    show(p.Label, p.Hidden ? HIDDEN : p.Text, box.left + X(k), box.top + Y(p.Hidden ? 0 : p.Value))
  }
  const clear = () => { setAt(-1); hide() }
  const every = Math.max(1, Math.ceil(n / Math.max(2, Math.floor(inner / 54))))

  return (
    <div className="an-areawrap" ref={wrapRef}>
      {width > 0 && (
        <svg width={width} height={H} tabIndex={0} role="img" aria-label={`${title}. ${points.map((p) => `${p.Label} ${p.Text}`).join(', ')}`}
          onPointerMove={(e) => point(Math.round(((e.clientX - e.currentTarget.getBoundingClientRect().left - left) / inner) * (n - 1)), e.currentTarget)}
          onPointerLeave={clear} onBlur={clear} onFocus={(e) => point(n - 1, e.currentTarget)}
          onKeyDown={(e) => { if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return; e.preventDefault(); point((at < 0 ? n - 1 : at) + (e.key === 'ArrowLeft' ? -1 : 1), e.currentTarget) }}>
          <defs><linearGradient id={id} x1="0" y1="0" x2="0" y2="1"><stop offset="0" className="an-fill0" /><stop offset="1" className="an-fill1" /></linearGradient></defs>
          {[0, 0.25, 0.5, 0.75, 1].map((t, i) => (
            <g key={t}>
              <line x1={left} x2={width - right} y1={Y(t * max)} y2={Y(t * max)} className={i ? 'an-gridline' : 'an-baseline'} />
              <text x={left - 8} y={Y(t * max) + 3.5} textAnchor="end" className="an-tick">{compact(t * max, ns)}</text>
            </g>
          ))}
          {points.map((p, i) => ((n - 1 - i) % every ? null : (
            <text key={i} x={X(i)} y={H - 7} textAnchor={i === 0 && n > 1 ? 'start' : i === n - 1 && n > 1 ? 'end' : 'middle'} className="an-tick">{p.Label}</text>
          )))}
          {firstForecast > 0 && (() => {
            const fut = points.slice(real)
            const xs = fut.map((_, k) => X(real + k))
            const hi = fut.map((p, k) => [xs[k], Y(k ? p.High : p.Value)])
            const lo = fut.map((p, k) => [xs[k], Y(k ? p.Low : p.Value)]).reverse()
            return (
              <>
                <path d={`M${hi.map((q) => q.join(',')).join(' L')} L${lo.map((q) => q.join(',')).join(' L')} Z`} className="an-band" />
                <path d={smooth(fut.map((p, k) => [xs[k], Y(p.Value)]))} className="an-line heavy an-forecast" />
              </>
            )
          })()}
          {runs(points.map((p) => (p.Forecast ? { ...p, Hidden: true } : p)), X, Y).map((run, k) => (run.length < 2
            ? <circle key={k} cx={run[0][0]} cy={run[0][1]} r="3.5" className="an-dot" />
            : (
              <g key={k}>
                <path d={`${smooth(run)} L${run[run.length - 1][0]},${Y(0)} L${run[0][0]},${Y(0)} Z`} fill={`url(#${id})`} className="an-fadein" />
                <path d={smooth(run)} className="an-line heavy an-drawn" pathLength="1" />
              </g>
            )))}
          {points.map((p, i) => (p.Hidden ? <text key={`h${i}`} x={X(i)} y={Y(0) - 4} textAnchor="middle" className="an-tick">×</text> : null))}
          {!end.Hidden && <><circle cx={X(real)} cy={Y(end.Value)} r="4" className="an-dot an-ping" /><circle cx={X(real)} cy={Y(end.Value)} r="4" className="an-dot" /></>}
          {at >= 0 && (
            <>
              <line x1={X(at)} x2={X(at)} y1={top} y2={top + tall} className="an-cross" />
              {!points[at].Hidden && <circle cx={X(at)} cy={Y(points[at].Value)} r="5" className="an-mark" />}
            </>
          )}
        </svg>
      )}
    </div>
  )
}

// ------------------------------------------------------------------ columns / waterfall
const Axis = ({ max, min = 0, style: ns }) => <div className="an-yaxis"><span>{compact(max, ns)}</span><span>{compact((max + min) / 2, ns)}</span><span>{compact(min, ns)}</span></div>

export function Columns({ c, style: ns }) {
  const max = niceMax(Math.max(0, ...c.Points.map((p) => p.Value)))
  return (
    <div className="an-plot" style={c.Points.length <= 4 ? { maxWidth: 70 + c.Points.length * 110 } : undefined}>
      <Axis max={max} style={ns} />
      <div className="an-area">
        {c.Points.map((p, i) => (
          <Hov key={i} label={p.Label} value={p.Hidden ? HIDDEN : p.Text} className={`an-col${p.Hidden ? ' hid' : ''}`}>
            {!p.Hidden && p.Value > 0 && <i style={{ height: `${Math.max(1, (p.Value / max) * 100)}%` }} />}
          </Hov>
        ))}
      </div>
      <div className="an-xaxis">{c.Points.map((p, i) => <span key={i}>{c.Points.length > 8 && i % 2 !== (c.Points.length - 1) % 2 ? '' : p.Label}</span>)}</div>
    </div>
  )
}

export function Waterfall({ c, style: ns }) {
  let level = 0
  const bars = c.Points.map((p) => {
    const from = p.Move === 'total' ? 0 : level
    const to = p.Move === 'total' ? p.Value : level + p.Value
    level = to
    return { p, low: Math.min(from, to), high: Math.max(from, to) }
  })
  const max = closeMax(Math.max(1, ...bars.map((x) => x.high)))
  return (
    <div>
      <div className="an-legend">{[['Total', 'an-total'], ['Added', 'an-up'], ['Taken away', 'an-down']].map(([t, k]) => <span key={t}><i className={k} />{t}</span>)}</div>
      <div className="an-plot">
        <Axis max={max} style={ns} />
        <div className="an-area">
          {bars.map((x, i) => (
            <Hov key={i} label={x.p.Label} value={x.p.Text} className="an-col an-float">
              <i className={x.p.Move === 'up' ? 'an-up' : x.p.Move === 'down' ? 'an-down' : 'an-total'} style={{ bottom: `${(x.low / max) * 100}%`, height: `${Math.max(0.6, ((x.high - x.low) / max) * 100)}%` }} />
            </Hov>
          ))}
        </div>
        <div className="an-xaxis an-wrapx">{c.Points.map((p, i) => <span key={i}><b>{p.Text}</b><em>{p.Label}</em></span>)}</div>
      </div>
    </div>
  )
}

// ------------------------------------------------------------------ names that can filter the dashboard
function GroupName({ label, point, canDrill, drill }) {
  if (!point || !canDrill(point)) return <span className="name" title={label}>{label}</span>
  return <button type="button" className="an-link name" title={`Show only ${label}`} onClick={() => drill(point.Drill)}>{label}</button>
}

export function Tracks({ c, canDrill, drill }) {
  const max = Math.max(1, ...c.Points.map((p) => p.Value))
  return (
    <div className="an-tracks">
      {c.Points.map((p, i) => {
        const pick = !p.Hidden && canDrill(p)
        return (
          <div key={i}>
            <div className="an-trackhead"><GroupName label={p.Label} point={p.Hidden ? null : p} canDrill={canDrill} drill={drill} /><b>{p.Text}</b></div>
            <Hov label={p.Label} value={p.Hidden ? HIDDEN : p.Text} className={`an-track${p.Hidden ? ' hid' : ''}${pick ? ' drill' : ''}`}>
              {!p.Hidden && <i style={{ width: `${Math.max(p.Value > 0 ? 2 : 0, (p.Value / max) * 100)}%`, opacity: Math.max(0.55, 1 - i * 0.09), animationDelay: `${i * 60}ms` }} />}
            </Hov>
          </div>
        )
      })}
    </div>
  )
}

// ------------------------------------------------------------------ ring with legend (share, make-up)
export function Ring({ slices, total, middle, middleSmall, canDrill, drill }) {
  const R = 52, around = 2 * Math.PI * R
  const [lit, setLit] = useState(-1)
  let before = 0
  return (
    <div className="an-ring">
      <div className="an-ringart">
        <svg viewBox="0 0 140 140" aria-hidden="true">
          <circle cx="70" cy="70" r={R} className="an-ringtrack" />
          {slices.map((s, i) => {
            const share = total > 0 ? s.value / total : 0
            const offset = before
            before += share
            if (share <= 0) return null
            const len = Math.max(1, share * around - (share < 0.999 ? 2 : 0))
            const pick = s.point && canDrill?.(s.point)
            return <circle key={i} cx="70" cy="70" r={R} className={`an-arc ${s.cls}${lit === i ? ' on' : ''}${lit >= 0 && lit !== i ? ' off' : ''}${pick ? ' pick' : ''}`} strokeDasharray={`${len} ${around}`} strokeDashoffset={-offset * around} transform="rotate(-90 70 70)"
              onPointerEnter={() => setLit(i)} onPointerLeave={() => setLit(-1)} onClick={pick ? () => drill(s.point.Drill) : undefined} />
          })}
        </svg>
        <div className="an-ringmid"><div><b>{lit < 0 ? middle : percent(slices[lit].value / total)}</b><span>{lit < 0 ? middleSmall : slices[lit].label}</span></div></div>
      </div>
      <div className="an-ringlist">
        {slices.map((s, i) => (
          <div key={i} className={`an-ringrow${lit === i ? ' on' : ''}`} tabIndex={0} aria-label={`${s.label}: ${s.text}, ${percent(total > 0 ? s.value / total : 0)}`}
            onPointerEnter={() => setLit(i)} onPointerLeave={() => setLit(-1)} onFocus={() => setLit(i)} onBlur={() => setLit(-1)}>
            <i className={s.cls} />
            {canDrill ? <GroupName label={s.label} point={s.point} canDrill={canDrill} drill={drill} /> : <span className="name">{s.label}</span>}
            <span className="amount">{s.text}</span><span className="share">{percent(total > 0 ? s.value / total : 0)}</span>
            {s.extra && <span className="extra">{s.extra}</span>}
          </div>
        ))}
      </div>
    </div>
  )
}

const MAX_SLICES = 6
export function Share({ c, canDrill, drill, style: ns }) {
  const total = c.Points.reduce((t, p) => t + p.Value, 0)
  if (c.Points.length < 2 || c.Points.some((p) => p.Hidden || p.Value < 0) || total <= 0) return <Tracks c={c} canDrill={canDrill} drill={drill} />
  const own = c.Points.length > MAX_SLICES ? MAX_SLICES - 1 : c.Points.length
  const slices = c.Points.slice(0, own).map((p, i) => ({ label: p.Label, value: p.Value, text: p.Text, point: p, cls: `an-s${i}` }))
  if (c.Points.length > own) {
    const rest = c.Points.slice(own).reduce((t, p) => t + p.Value, 0)
    slices.push({ label: `Other (${c.Points.length - own})`, value: rest, text: number(Math.round(rest), ns), cls: 'an-sx' })
  }
  return <Ring slices={slices} total={total} middle={c.Unit ? number(total, ns) : compact(total, ns)} middleSmall={c.Unit || 'total'} canDrill={canDrill} drill={drill} />
}

const Tiles = ({ list }) => (list?.length ? <div className="an-tiles">{list.map((t, i) => <div key={i} className="an-tile"><span className="l">{t.Label}</span><b>{t.Value}</b><span className="s">{t.Note}</span></div>)}</div> : null)

export function Bands({ c }) {
  const max = Math.max(1, ...c.Points.map((p) => p.Value))
  const all = c.Points.reduce((t, p) => t + p.Value, 0)
  return (
    <div>
      <div className="an-bands">
        {c.Points.map((p, i) => (
          <Hov key={i} label={p.Label} value={`${p.Text} (${percent(all ? p.Value / all : 0)})`} className={`an-band-col${p.Value === max ? ' top' : ''}`}>
            <b>{p.Text}</b><div className="stem"><i style={{ height: `${(p.Value / max) * 100}%`, animationDelay: `${i * 60}ms` }} /></div><span>{p.Label}</span>
          </Hov>
        ))}
      </div>
      <Tiles list={c.Tiles} />
    </div>
  )
}

/** A total made of parts (stacked): a ring for one month with each part's change, and a split bar for every month. */
export function MakeUp({ c, style: ns }) {
  const months = useMemo(() => c.Points.map((p, i) => ({ p, at: i })).filter((m) => m.p.Hidden || (m.p.Parts && m.p.Value > 0.005)), [c])
  const open = months.filter((m) => !m.p.Hidden)
  const used = useMemo(() => c.Series.map((_, i) => i).filter((i) => c.Points.some((p) => p.Parts && Math.abs(p.Parts[i]) > 0.005)), [c])
  const [chosen, setChosen] = useState(open.length ? open[open.length - 1].at : -1)
  if (!open.length) return <div className="an-none">{months.length ? 'Every month is hidden to protect individuals.' : 'No data for this selection.'}</div>
  const cur = open.find((m) => m.at === chosen) || open[open.length - 1]
  const now = cur.p
  const earlier = cur.at > 0 ? c.Points[cur.at - 1] : null
  const comparable = earlier && !earlier.Hidden && earlier.Parts && earlier.Value > 0.005
  const slices = used.filter((i) => now.Parts[i] > 0.005 || (comparable && earlier.Parts[i] > 0.005)).map((i) => {
    let change = ''
    if (comparable) {
      const was = earlier.Parts[i]
      const moved = was > 0.005 ? ((now.Parts[i] - was) / was) * 100 : null
      change = moved === null ? `new in ${now.Label}` : Math.abs(moved) < 0.05 ? `same as ${earlier.Label}` : `${moved > 0 ? '▲ ' : '▼ '}${Math.abs(moved).toFixed(1)}% on ${earlier.Label}`
    }
    return { label: c.Series[i], value: Math.max(0, now.Parts[i]), text: now.PartTexts[i], cls: `an-s${i % 6}`, extra: change }
  })
  const biggest = Math.max(1, ...open.map((m) => m.p.Value))
  return (
    <div>
      {open.length > 1 && (
        <div className="an-pickrow"><div className="an-seg" role="group" aria-label="Month shown in the ring">
          {open.slice(-4).map((m) => <button key={m.at} type="button" aria-pressed={m.at === cur.at} onClick={() => setChosen(m.at)}>{m.p.Label}</button>)}
        </div></div>
      )}
      <Ring slices={slices} total={now.Value} middle={compact(now.Value, ns)} middleSmall={now.Label} />
      <div className="an-caps">Month by month</div>
      <div className="an-history">
        {months.slice().reverse().map((m) => (m.p.Hidden
          ? <div key={m.at} className="an-past"><span>{m.p.Label}</span><span /><b>hidden</b></div>
          : (
            <button key={m.at} type="button" className={`an-past${m.at === cur.at ? ' on' : ''}`} onClick={() => setChosen(m.at)}>
              <span>{m.p.Label}</span>
              <span className="an-splitbox"><span className="an-split" style={{ width: `${(m.p.Value / biggest) * 100}%` }}>
                {used.map((i) => (m.p.Parts[i] > 0.005 ? <i key={i} className={`an-s${i % 6}`} style={{ flexGrow: m.p.Parts[i] }} /> : null))}
              </span></span>
              <b>{m.p.Text}</b>
            </button>
          )))}
      </div>
    </div>
  )
}

function Gauge({ share, size, text }) {
  const r = 17, around = 2 * Math.PI * r
  return (
    <span className={`an-gauge${size > 60 ? ' big' : ''}`}>
      <svg viewBox="0 0 42 42" width={size} height={size} aria-hidden="true">
        <circle cx="21" cy="21" r={r} className="an-gaugetrack" />
        {share > 0 && <circle cx="21" cy="21" r={r} className="an-gaugefill" strokeDasharray={around} strokeDashoffset={around * (1 - Math.min(1, share))} transform="rotate(-90 21 21)" />}
      </svg>
      <b>{text}</b>
    </span>
  )
}

/** How complete records are: one overall ring, then a ring for every detail. */
export function Quality({ c, style: ns }) {
  const people = c.Points.length ? c.Points[0].Of_ : 0
  const filled = (p) => Math.round((p.Value / 100) * people)
  const done = c.Points.reduce((t, p) => t + filled(p), 0)
  const wanted = people * c.Points.length
  const state = (v) => (v >= 80 ? ['good', '✓ Good'] : v >= 50 ? ['part', '◐ Partly filled'] : ['poor', '! Mostly missing'])
  const weakest = c.Points.reduce((m, p) => (p.Value < m.Value ? p : m), c.Points[0])
  return (
    <div>
      <div className="an-qsummary">
        <Gauge share={wanted ? done / wanted : 0} size={112} text={percent(wanted ? done / wanted : 0)} />
        <div className="an-qwords"><b>Records filled in</b><span>{number(done, ns)} of {number(wanted, ns)} details, in {number(people, ns)} records</span></div>
        <Tiles list={[
          { Label: 'Good', Value: String(c.Points.filter((p) => p.Value >= 80).length), Note: '80% or more' },
          { Label: 'Mostly missing', Value: String(c.Points.filter((p) => p.Value < 50).length), Note: 'under 50%' },
          { Label: 'Weakest', Value: weakest.Label, Note: `${weakest.Text} filled in` }]} />
      </div>
      <div className="an-qgrid">
        {c.Points.map((p, i) => {
          const have = filled(p), missing = people - have, [kind, label] = state(p.Value)
          return (
            <div key={i} className="an-qcard an-in" style={{ animationDelay: `${i * 40}ms` }}>
              <Gauge share={p.Value / 100} size={56} text={p.Text} />
              <div className="an-qtext"><b>{p.Label}</b><span>{missing ? `${missing} missing · ${have} filled` : `all ${have} filled`}</span><em className={`an-state ${kind}`}>{label}</em></div>
            </div>
          )
        })}
      </div>
    </div>
  )
}

/** A block per row, a tile per column with people, stronger colour for more. */
export function HeatBoard({ c, drill, style: ns }) {
  const most = Math.max(1, ...c.HeatRows.flatMap((r) => r.Cells.map((x) => x.Value)))
  return (
    <div className="an-board">
      {c.HeatRows.map((row) => {
        const there = row.Cells.map((cell, i) => ({ cell, name: c.HeatColumns[i] })).filter((x) => x.cell.Value > 0).sort((a, b) => b.cell.Value - a.cell.Value)
        const total = there.reduce((t, x) => t + x.cell.Value, 0)
        return (
          <section key={row.Label}>
            <div className="an-boardhead"><b>{row.Label}</b><span>{number(total, ns)} · {there.length} {there.length === 1 ? c.AcrossOne : c.AcrossMany}</span></div>
            <div className="an-boardgrid">
              {there.map((x, i) => {
                const share = x.cell.Value / total
                return (
                  <button key={x.name} type="button" className="an-dtile an-in" disabled={!x.cell.Drill} title={`Show only ${x.name} in ${row.Label}`}
                    style={{ '--heat': `${Math.round(6 + (30 * x.cell.Value) / most)}%`, animationDelay: `${i * 35}ms` }} onClick={() => drill(x.cell.Drill)}>
                    <span className="name">{x.name}</span>
                    <span className="figures"><b>{x.cell.Value}</b><em>{percent(share)}</em></span>
                    <span className="bar"><i style={{ width: `${Math.max(3, share * 100)}%` }} /></span>
                  </button>
                )
              })}
            </div>
          </section>
        )
      })}
    </div>
  )
}
