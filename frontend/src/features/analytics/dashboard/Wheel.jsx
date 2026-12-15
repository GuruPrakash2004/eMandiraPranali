import { useEffect, useId, useMemo, useRef, useState } from 'react'

// The wedge wheel (ported from the sidecar's wheel.js): each wedge's fill reaches as far as its value, springs open on load
// and lifts a little under the pointer. Wedges are buttons when the point has a Drill (a click filters the dashboard).
const SIZE = 360, C = SIZE / 2, R_IN = 34, R_OUT = 162, R_FILL = 150, GAP = 2.2, R_LABEL = 112

/** A ring sector with rounded corners and an even gap to its neighbours (spans under 180 degrees). */
function sector(rIn, rOut, startDeg, endDeg, halfGap, crIn, crOut) {
  const outer = Math.max(rIn + 2, rOut)
  const a1 = ((startDeg - 90) * Math.PI) / 180, a2 = ((endDeg - 90) * Math.PI) / 180, span = a2 - a1
  const at = (r, a) => [C + r * Math.cos(a), C + r * Math.sin(a)]
  const lean = (v, r) => Math.asin(Math.min(0.99, v / Math.max(r, 0.001)))
  let co = Math.min(crOut, (outer - rIn) * 0.45, outer * span * 0.38)
  let ci = Math.min(crIn, (outer - rIn) * 0.45, rIn * span * 0.35)
  let rco = outer - co, offO = lean(halfGap + co, rco)
  if (offO * 2 >= span) { co = Math.max(0.5, (outer * Math.sin(span / 2) - halfGap) / (1 + Math.sin(span / 2))); rco = outer - co; offO = lean(halfGap + co, rco) }
  let rci = rIn + ci, offI = lean(halfGap + ci, rci)
  if (offI * 2 >= span) { ci = Math.max(0.5, (rIn * Math.sin(span / 2) - halfGap) / (1 - Math.sin(span / 2))); rci = rIn + ci; offI = lean(halfGap + ci, rci) }
  const cO1 = at(rco, a1 + offO), cO2 = at(rco, a2 - offO), cI1 = at(rci, a1 + offI), cI2 = at(rci, a2 - offI)
  const side = (c, r, a, s) => [c[0] + r * Math.sin(a) * s, c[1] - r * Math.cos(a) * s]
  const p = (q) => `${q[0].toFixed(2)} ${q[1].toFixed(2)}`
  const arc = (r, sweep, to) => `A ${r.toFixed(2)} ${r.toFixed(2)} 0 0 ${sweep} ${p(to)}`
  return [`M ${p(side(cO1, co, a1, 1))}`, arc(co, 1, at(outer, a1 + offO)), arc(outer, 1, at(outer, a2 - offO)), arc(co, 1, side(cO2, co, a2, -1)),
    `L ${p(side(cI2, ci, a2, -1))}`, arc(ci, 1, at(rIn, a2 - offI)), arc(rIn, 0, at(rIn, a1 + offI)), arc(ci, 1, side(cI1, ci, a1, 1)), 'Z'].join(' ')
}

const short = (t) => (t.length > 12 ? `${t.slice(0, 11)}…` : t)
const reduced = () => typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

export default function Wheel({ points, selected, canPick, onPick, label = 'Wheel' }) {
  const uid = useId().replace(/:/g, '')
  const max = Math.max(1, ...points.map((p) => p.Value))
  const total = points.reduce((t, p) => t + p.Value, 0)
  const step = 360 / points.length
  const targets = useMemo(() => points.map((p) => R_IN + (p.Value / max) * (R_FILL - R_IN)), [points, max])
  const [focus, setFocus] = useState(-1)
  const [state, setState] = useState(() => points.map((_, i) => ({ radius: reduced() ? targets[i] : R_IN + 8, lift: 0 })))
  const sim = useRef({ s: points.map(() => ({ v: 0, lv: 0 })), w: state, born: performance.now() })

  useEffect(() => {
    if (reduced()) { setState(points.map((_, i) => ({ radius: targets[i], lift: focus === i ? 6 : 0 }))); return undefined }
    let frame = 0, last = performance.now()
    const tick = (now) => {
      const dt = Math.min(0.032, Math.max(0.001, (now - last) / 1000))
      last = now
      let moving = false
      const next = sim.current.w.map((w, i) => {
        if (now - sim.current.born < i * 30) { moving = true; return w }
        const s = sim.current.s[i] || (sim.current.s[i] = { v: 0, lv: 0 })
        const lift = focus === i ? 6 : 0
        s.v += (((targets[i] - w.radius) * 320 - s.v * 25) / 0.75) * dt
        s.lv += (((lift - w.lift) * 320 - s.lv * 25) / 0.75) * dt
        const out = { radius: w.radius + s.v * dt, lift: w.lift + s.lv * dt }
        if (Math.abs(targets[i] - out.radius) > 0.05 || Math.abs(s.v) > 0.05 || Math.abs(lift - out.lift) > 0.05 || Math.abs(s.lv) > 0.05) moving = true
        else { out.radius = targets[i]; out.lift = lift }
        return out
      })
      sim.current.w = next
      setState(next)
      if (moving) frame = requestAnimationFrame(tick)
    }
    frame = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frame)
  }, [focus, targets, points])

  const shown = focus >= 0 ? focus : selected
  const p = shown >= 0 ? points[shown] : null
  return (
    <div>
      <div className="an-wheel">
        <svg viewBox={`0 0 ${SIZE} ${SIZE}`} role="group" aria-label={label}>
          <defs>
            <radialGradient id={`${uid}t`} gradientUnits="userSpaceOnUse" cx={C} cy={C} r={R_OUT}>
              <stop offset="0" className="an-w-t0" /><stop offset="0.6" className="an-w-t0" /><stop offset="0.86" className="an-w-t1" /><stop offset="1" className="an-w-t2" />
            </radialGradient>
            <filter id={`${uid}b`} x="-25%" y="-25%" width="150%" height="150%"><feGaussianBlur stdDeviation="3.5" /></filter>
          </defs>
          {points.map((point, i) => {
            const start = i * step, end = start + step, mid = ((start + step / 2 - 90) * Math.PI) / 180
            const w = state[i] || { radius: targets[i], lift: 0 }
            const along = (r) => [C + r * Math.cos(mid), C + r * Math.sin(mid)]
            const reach = Math.min(R_OUT - 3, w.radius + w.lift)
            const d = sector(R_IN, reach, start, end, GAP / 2, 7, 12)
            const a = along(R_IN), b = along(Math.max(R_IN + 9, reach)), at = along(R_LABEL)
            const pickable = canPick(i)
            const g = (kind, stops) => (
              <linearGradient id={`${uid}${kind}${i}`} gradientUnits="userSpaceOnUse" x1={a[0]} y1={a[1]} x2={b[0]} y2={b[1]}>
                {stops.map(([o, cls]) => <stop key={o} offset={o} className={cls} />)}
              </linearGradient>
            )
            return (
              <g key={point.Label} className={`an-w${pickable ? ' pick' : ''}${shown >= 0 && shown !== i ? ' dim' : ''}${shown === i ? ' on' : ''}`} tabIndex={0} role="button" aria-label={`${point.Label}: ${point.Text}`} aria-pressed={selected === i}
                onMouseEnter={() => setFocus(i)} onMouseLeave={() => setFocus(-1)} onFocus={() => setFocus(i)} onBlur={() => setFocus(-1)}
                onClick={pickable ? () => onPick(i) : undefined} onKeyDown={pickable ? (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onPick(i) } } : undefined}>
                <title>{point.Label}: {point.Text}</title>
                <defs>
                  {g('f', [['0', 'an-w-f0'], ['0.4', 'an-w-f1'], ['0.72', 'an-w-f2'], ['0.9', 'an-w-f3'], ['1', 'an-w-f4']])}
                  {g('r', [['0', 'an-w-r0'], ['0.6', 'an-w-r1'], ['0.9', 'an-w-r2'], ['1', 'an-w-r3']])}
                  <clipPath id={`${uid}c${i}`}><path d={d} /></clipPath>
                </defs>
                <path className="an-w-track" fill={`url(#${uid}t)`} d={sector(R_IN, R_OUT + w.lift * 0.8, start, end, GAP / 2, 7, 14)} />
                <g clipPath={`url(#${uid}c${i})`}>
                  <path d={d} fill={`url(#${uid}f${i})`} />
                  <path d={d} fill="none" stroke={`url(#${uid}r${i})`} strokeWidth="11" filter={`url(#${uid}b)`} />
                  <path d={d} fill="none" stroke={`url(#${uid}r${i})`} strokeWidth="2" />
                </g>
                <text x={at[0]} y={at[1] - 3} className="an-w-value">{point.Text}</text>
                <text x={at[0]} y={at[1] + 11} className="an-w-name">{short(point.Label)}</text>
              </g>
            )
          })}
        </svg>
        <div className="an-wheel-hub"><b>{p ? p.Text : total}</b></div>
      </div>
      <div className="an-wheel-caption" aria-live="polite">{p ? `${p.Label}: ${p.Text} of ${total}` : `All shown: ${total}`}</div>
    </div>
  )
}
