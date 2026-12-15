import { useState } from 'react'
import { Button } from '@mantine/core'
import { hueOf, initials } from './format'

const ORDINAL = ['', '1st', '2nd', '3rd']

export function Avatar({ name, photo }) {
  const [broken, setBroken] = useState(false)
  return (
    <span className="an-avatar" style={{ '--h': hueOf(name) }} aria-hidden="true">
      {initials(name)}
      {photo && !broken && <img src={photo} alt="" loading="lazy" onError={() => setBroken(true)} />}
    </span>
  )
}

function Folder({ g }) {
  const [open, setOpen] = useState(true)
  return (
    <section className="an-ffile">
      <div className="an-fhead"><h3>{g.kind}</h3><span>{g.period}{g.period ? ' · ' : ''}Top {g.items.length}</span></div>
      {open && (
        <div className="an-prints">
          {g.items.map((w) => {
            const pct = Math.max(0, Math.min(100, parseFloat(w.Score) || 0))
            return (
              <div key={w.Rank + w.Name} className={`an-print an-in rk${Math.min(3, w.Rank)}`}>
                <span className="an-medal" title={`${ORDINAL[w.Rank] || ''} place`}>{w.Rank}</span>
                <div className="top">
                  <Avatar name={w.Name} photo={w.Photo} />
                  <div><span className="an-pname">{w.Name}</span><span className="an-pdet">{[w.Designation, w.Department].filter(Boolean).join(' · ') || w.Code}</span></div>
                  <div className="an-pring" style={{ '--pct': pct }}><div><b>{Math.round(pct)}</b><small>/ 100</small></div></div>
                </div>
                <ul className="an-pfacts">{(w.Achievements || []).slice(0, 3).map((t) => <li key={t}>{t}</li>)}</ul>
              </div>
            )
          })}
        </div>
      )}
      {g.items[0]?.Note && open && <div className="an-note">{g.items[0].Note}</div>}
      <Button variant="subtle" size="compact-xs" color="kumkum" mt={6} aria-expanded={open} onClick={() => setOpen((o) => !o)}>{open ? 'Close file' : 'Open file'}</Button>
    </section>
  )
}

/** Top three of anything (the screen's optional Winners). */
export default function Winners({ list }) {
  const kinds = []
  list.forEach((w) => { let g = kinds.find((k) => k.kind === w.Kind); if (!g) kinds.push(g = { kind: w.Kind, period: w.Period, items: [] }); g.items.push(w) })
  return <div className="an-folders">{kinds.map((g) => <Folder key={g.kind} g={g} />)}</div>
}
