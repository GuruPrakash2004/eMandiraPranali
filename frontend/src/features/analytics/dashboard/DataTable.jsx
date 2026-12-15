import { useMemo, useState } from 'react'
import { compareKeys, sortKey } from './format'

/** A sortable table: the first click sorts (numbers high to low, text A to Z), the second reverses. */
export default function DataTable({ headings, numeric = [], rows, collapsed }) {
  const [sorted, setSorted] = useState({ col: -1, dir: 1 })
  const keyed = useMemo(() => rows.map((cells, n) => ({ cells, n, keys: cells.map((c) => sortKey(c)) })), [rows])
  const items = useMemo(() => (sorted.col < 0 ? keyed : keyed.slice().sort((a, b) => compareKeys(a.keys[sorted.col], b.keys[sorted.col], sorted.dir))), [keyed, sorted])
  const click = (i) => setSorted((s) => ({ col: i, dir: s.col === i ? -s.dir : numeric.includes(i) ? -1 : 1 }))
  return (
    <div className={`an-tablewrap${collapsed ? ' an-collapsed' : ''}`}>
      <table className="an-table">
        <thead>
          <tr>
            {headings.map((h, i) => (
              <th key={i} className={numeric.includes(i) ? 'num' : ''} aria-sort={sorted.col === i ? (sorted.dir > 0 ? 'ascending' : 'descending') : undefined}>
                <button type="button" className="an-sort" onClick={() => click(i)}>{h}</button>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>{items.map((it) => <tr key={it.n}>{it.cells.map((c, i) => <td key={i} className={numeric.includes(i) ? 'num' : ''}>{c}</td>)}</tr>)}</tbody>
      </table>
    </div>
  )
}
