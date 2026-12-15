// Number, axis and table helpers shared by the Seva Analytics charts (ported from the sidecar's dashboard.js).

export const niceMax = (v) => {
  if (v <= 4) return 4
  const p = 10 ** Math.floor(Math.log10(v))
  const m = v / p
  return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 4 ? 4 : m <= 5 ? 5 : 10) * p
}

/** A tighter top than niceMax, so the small steps of a waterfall stay as tall as an axis from zero allows. */
export const closeMax = (v) => {
  const p = 10 ** Math.floor(Math.log10(v))
  const m = v / p
  return ([1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10].find((s) => m <= s) || 10) * p
}

const trim = (n) => String(Math.round(n * 10) / 10)

export function compact(v, style = 'indian') {
  if (style === 'international') {
    if (Math.abs(v) >= 1e9) return `${trim(v / 1e9)} B`
    if (Math.abs(v) >= 1e6) return `${trim(v / 1e6)} M`
    if (Math.abs(v) >= 1e3) return `${trim(v / 1e3)} K`
    return trim(v)
  }
  if (v >= 1e7) return `${trim(v / 1e7)} Cr`
  if (v >= 1e5) return `${trim(v / 1e5)} L`
  if (v >= 1e3) return `${trim(v / 1e3)} K`
  return trim(v)
}

export const number = (v, style = 'indian') => Number(v).toLocaleString(style === 'indian' ? 'en-IN' : 'en-US')

export const percent = (share) => (share <= 0 ? '0%' : share < 0.01 ? '<1%' : `${Math.round(share * 100)}%`)

/** A smooth line through [x, y] pairs; control points are level with their ends, so it never overshoots. */
export function smooth(points) {
  let d = `M${points[0][0]},${points[0][1]}`
  for (let i = 1; i < points.length; i++) {
    const [x0, y0] = points[i - 1]
    const [x1, y1] = points[i]
    const mid = (x0 + x1) / 2
    d += ` C${mid},${y0} ${mid},${y1} ${x1},${y1}`
  }
  return d
}

/** Unbroken runs of shown points: the line stops at a hidden month instead of guessing across it. */
export function runs(points, X, Y) {
  const all = [[]]
  points.forEach((p, i) => { if (p.Hidden) all.push([]); else all[all.length - 1].push([X(i), Y(p.Value)]) })
  return all.filter((r) => r.length)
}

export const monthName = (m) => {
  const d = new Date(`${m}-01T00:00:00`)
  return Number.isNaN(d.getTime()) ? m : d.toLocaleDateString('en-GB', { month: 'long', year: 'numeric' })
}

export const hueOf = (text) => { let h = 0; for (let i = 0; i < text.length; i++) h = (h * 31 + text.charCodeAt(i)) % 360; return h }

export function initials(name) {
  const words = String(name).replace(/[^\p{L}\p{N} ]/gu, ' ').trim().split(/\s+/)
  return ((words[0] || '?')[0] + (words.length > 1 ? words[words.length - 1][0] : '')).toUpperCase()
}

/** What a cell sorts by: dates as dates, "12,345" or "4 of 5" as numbers, anything else as text; blanks last. */
export function sortKey(text) {
  const t = String(text ?? '').trim()
  if (!t || t === '-' || /^hidden$/i.test(t)) return null
  let m = /^(\d{2})-(\d{2})-(\d{4})$/.exec(t)
  if (m) return Date.UTC(+m[3], m[2] - 1, +m[1])
  if (/^\d{4}-\d{2}-\d{2}$/.test(t)) return Date.parse(t)
  m = /^([A-Z][a-z]{2}) (\d{2})$/.exec(t)
  if (m) { const mo = 'JanFebMarAprMayJunJulAugSepOctNovDec'.indexOf(m[1]); if (mo >= 0) return Date.UTC(2000 + +m[2], mo / 3, 1) }
  m = /^[+-]?\d[\d,]*(\.\d+)?(?=$|%| of )/.exec(t.replace(/^([+-]?)[^\d\s+-]{1,3}(?=\d)/, '$1'))   // a leading ₹ does not make money text
  return m ? parseFloat(m[0].replace(/,/g, '')) : t
}

export function compareKeys(a, b, dir) {
  if (a === null || b === null) return a === b ? 0 : a === null ? 1 : -1
  if (typeof a === 'number' && typeof b === 'number') return (a - b) * dir
  return String(a).localeCompare(String(b), undefined, { numeric: true, sensitivity: 'base' }) * dir
}

export const HIDDEN = 'Hidden to protect individuals'
