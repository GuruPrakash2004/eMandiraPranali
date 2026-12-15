import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'

const TipContext = createContext({ show: () => {}, hide: () => {} })
export const useTip = () => useContext(TipContext)

/** One shared hover/focus tooltip for every chart (position is fixed to the viewport). */
export function TipProvider({ children }) {
  const [tip, setTip] = useState(null)
  const ref = useRef(null)
  const show = useCallback((label, value, x, y) => setTip({ label, value, x, y }), [])
  const hide = useCallback(() => setTip(null), [])
  useEffect(() => { window.addEventListener('scroll', hide, true); return () => window.removeEventListener('scroll', hide, true) }, [hide])
  const api = useMemo(() => ({ show, hide }), [show, hide])
  const style = tip && {
    left: Math.max(8, Math.min(tip.x + 12, window.innerWidth - (ref.current?.offsetWidth || 120) - 8)),
    top: Math.max(8, tip.y - (ref.current?.offsetHeight || 40) - 10),
  }
  return (
    <TipContext.Provider value={api}>
      {children}
      {tip && <div ref={ref} className="an-tip" role="tooltip" style={style}><b>{tip.value}</b><span>{tip.label}</span></div>}
    </TipContext.Provider>
  )
}

/** Props that make an element show `value` under `label` on hover and keyboard focus. */
export function useHover(label, value) {
  const { show, hide } = useTip()
  const at = (e, el) => {
    const box = el.getBoundingClientRect()
    show(label, value, e?.clientX ?? box.left + box.width / 2, e?.clientY ?? box.top)
  }
  return {
    tabIndex: 0,
    'aria-label': `${label}: ${value}`,
    onMouseMove: (e) => at(e, e.currentTarget),
    onFocus: (e) => at(null, e.currentTarget),
    onMouseLeave: hide,
    onBlur: hide,
  }
}
