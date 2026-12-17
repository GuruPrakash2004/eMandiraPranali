import { Group, TextInput } from '@mantine/core'
import { useEffect, useState } from 'react'
import { notifications } from '@mantine/notifications'
import { Search } from 'lucide-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { DateInput } from './AppDates'
import * as metaApi from '../../api/endpoints/meta'

/**
 * Bill no + bill date of an entry screen, for the right of its title row (PageHeader `right`): the prefix, the number the
 * next save will get and its printed form, then the date. While a saved record is open the number is that record's.
 *
 *   docId      the document (UtlTransactions.DocID)
 *   prefix / type   what picks the number series (optional; the document's first allowed prefix by default)
 *   fetchNo    optional override () => Promise<{ prefix, seq, print_no }> for documents whose series depends on something else (Seva: the Sannidhi)
 *   viewNo     printed number of the record being viewed (hides the preview)
 *   dateLabel  caption above the date
 *   seqOverride  number typed for the new entry (replaces the preview number)
 *   onGoto     optional async (typedNo) => boolean; makes the number box a search field: type the number, Enter calls it to open that record
 */
export default function DocNoDate({ docId, prefix, type, fetchNo, queryExtra = '', viewNo, date, onDate, dateDisabled = false, dateLabel = 'Date', dateAria, noDate = false, enabled = true, onGoto, seqOverride = null }) {
  const queryClient = useQueryClient()
  const [goto, setGoto] = useState(null) // what is being typed in the number box (null = show the current number)
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    const again = () => queryClient.invalidateQueries({ queryKey: ['doc-next-no'] })
    window.addEventListener('vt-doc-written', again)
    return () => window.removeEventListener('vt-doc-written', again)
  }, [queryClient])
  const { data: nextNo } = useQuery({
    queryKey: ['doc-next-no', docId, prefix ?? null, type ?? null, queryExtra],
    queryFn: () => (fetchNo ? fetchNo() : metaApi.getDocNextNo(docId, { ...(prefix != null && prefix !== '' ? { prefix } : {}), ...(type ? { type } : {}) })),
    enabled,
    staleTime: 0,
    refetchOnMount: 'always',
    retry: 0,
  })
  // printed form of the typed number: the preview's own number with its last 5 digits swapped
  // the number the screen is on (the open bill's, the typed one, or the next to be given): prefilled in the search box
  const shownSeq = viewNo ? String(parseInt(String(viewNo).slice(-5), 10) || '') : seqOverride ? String(seqOverride) : nextNo?.seq != null ? String(nextNo.seq) : ''
  const printed = viewNo || (seqOverride && nextNo?.print_no ? String(nextNo.print_no).replace(/\d{5}$/, String(seqOverride).padStart(5, '0')) : nextNo?.print_no)
  const label = `${nextNo?.short_form || 'Bill'} No.`
  const caption = { fontWeight: 700, fontSize: 'var(--mantine-font-size-sm)', whiteSpace: 'nowrap' }
  // the bill number itself: solid maroon with gold text so it stands out, for a new entry and for a saved record alike
  const strong = { background: 'linear-gradient(160deg, var(--vt-g1) 0%, var(--vt-g3) 100%)', color: '#F4E1A6', border: '1px solid rgba(244,225,166,0.35)', fontWeight: 800, letterSpacing: 0.4, fontSize: 'var(--mantine-font-size-md)', height: 36, paddingInline: 14, borderRadius: 10, display: 'inline-flex', alignItems: 'center', whiteSpace: 'nowrap' }
  return (
    // wraps: on a phone the date goes under the bill number instead of making the page wider than the screen
    <Group gap={16} align="center" wrap="wrap" data-no-autofocus>
      {viewNo || nextNo || onGoto ? (
        <Group gap={8} wrap="wrap" align="center" aria-label="Bill number">
          <span style={caption}>{label}</span>
          {printed ? <span style={strong} aria-label="Printed bill number">{printed}</span> : null}
          {onGoto && (
            // separate search box: type a number + Enter = open that bill if it exists, otherwise the next bill is saved with that number
            <TextInput
              value={goto ?? shownSeq}
              disabled={busy}
              w={150}
              placeholder="Enter bill no."
              inputMode="numeric"
              maxLength={5}
              onFocus={(e) => { const el = e.currentTarget; setTimeout(() => el.select(), 0) }}
              aria-label="Find or set bill number"
              title="Type a number and press Enter: opens that bill if it exists, otherwise the next bill is saved with that number (Esc to clear)"
              leftSection={<Search size={14} />}
              styles={{ input: { height: 36, minHeight: 36, fontWeight: 600, borderRadius: 10, background: 'var(--vt-sandal)', borderColor: 'var(--vt-line)' }, section: { color: 'var(--vt-accent)' } }}
              onChange={(e) => setGoto(e.currentTarget.value.replace(/\D/g, ''))}
              onBlur={() => setGoto(null)}
              onKeyDown={async (e) => {
                if (e.key === 'Escape') return setGoto(null)
                if (e.key !== 'Enter') return
                e.preventDefault()
                e.stopPropagation() // Enter here must not also submit / save the form
                if (!goto || goto === shownSeq) { e.currentTarget.blur(); return } // already on that number
                if (Number(goto) < 1) { notifications.show({ message: 'Enter a bill number from 1 to 99999', color: 'yellow' }); return }
                setBusy(true)
                try { await onGoto(goto, nextNo?.prefix) } finally { setBusy(false); setGoto(null) }
              }}
            />
          )}
        </Group>
      ) : null}
      {!noDate && (
        <Group gap={8} wrap="nowrap" align="center">
          <span style={caption}>{dateLabel}</span>
          <DateInput aria-label={dateAria || 'Document date'} valueFormat="DD-MMM-YYYY" value={date} onChange={(v) => v && onDate(v)} disabled={dateDisabled} className={dateDisabled ? 'vt-docdate-locked' : undefined} w={150} />
        </Group>
      )}
    </Group>
  )
}
