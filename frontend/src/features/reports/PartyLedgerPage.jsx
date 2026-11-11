import { useMemo, useState } from 'react'
import { Button, Card, Checkbox, Group, Stack, Text } from '@mantine/core'
import { DatePickerInput } from '../../components/ui/AppDates'
import { useQuery } from '@tanstack/react-query'
import { Eye, FileSpreadsheet, X } from 'lucide-react'
import { notifications } from '@mantine/notifications'
import { useNavigate, useSearchParams } from 'react-router-dom'
import dayjs from 'dayjs'
import * as reportsApi from '../../api/endpoints/reports'
import ScaleGrid from '../../components/ui/ScaleGrid'
import MultiSelectModal from '../../components/ui/MultiSelectModal'
import ReportPrintButtons from '../../components/ui/ReportPrint'
import { PageHeader } from '../../components/ui/EntryParts'
import { downloadXls } from '../../utils/xls'
import { isoDate } from '../../utils/format'
import { exportValue } from '../../utils/reportCells'
import useOpenDocument from '../../hooks/useOpenDocument'

const n2 = (v) => (v == null || v === '' ? '' : Number(v).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 }))
const drcr = (v) => {
  if (v == null) return ''
  const a = Math.abs(Number(v))
  return a < 0.005 ? '0.00' : `${n2(a)} ${Number(v) > 0 ? 'Dr' : 'Cr'}`
}
const d8 = (v) => (v ? dayjs(v).format('DD/MM/YYYY') : '')

/**
 * Customer / Supplier Ledger (legacy FrmRptPartyLedger): for the period, every party's postings with Doc Type, Doc No, Doc Ref,
 * Narration, Doc Date, Due Date, Debit, Credit and a running Dr / Cr balance, a SubTotal per party and a Grand Total.
 * "Select Customer/Supplier" and "Select ... Group" open checklists. Double-click a line to open its document.
 */
export default function PartyLedgerPage() {
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const kind = params.get('kind') === 'customer' ? 'customer' : 'supplier'
  const label = kind === 'customer' ? 'Customer' : 'Supplier'
  const fyStart = dayjs().month() >= 3 ? dayjs().month(3).startOf('month').toDate() : dayjs().subtract(1, 'year').month(3).startOf('month').toDate()
  const [from, setFrom] = useState(fyStart)
  const [to, setTo] = useState(new Date())
  const [selParty, setSelParty] = useState(false)
  const [selGroup, setSelGroup] = useState(false)
  const [picked, setPicked] = useState([])
  const [groups, setGroups] = useState([])
  const [open, setOpen] = useState(null) // 'party' | 'group'
  const [result, setResult] = useState(null)
  const [loading, setLoading] = useState(false)
  const openDoc = useOpenDocument()

  const { data: accounts = [] } = useQuery({ queryKey: ['party-gl-accounts', kind], queryFn: () => reportsApi.partyGlAccounts(kind) })
  const { data: groupList = [] } = useQuery({ queryKey: ['party-ledger-groups', kind], queryFn: () => reportsApi.partyLedgerGroups(kind) })

  async function view() {
    if (from > to) return notifications.show({ message: 'Invalid Date Range!', color: 'red' })
    setLoading(true)
    try {
      const r = await reportsApi.runPartyLedger({
        kind,
        from_date: isoDate(from),
        to_date: isoDate(to),
        ac_ids: selParty && picked.length ? picked.map(Number) : undefined,
        group_ids: selGroup && groups.length ? groups.map(Number) : undefined,
      })
      setResult(r)
    } catch (e) {
      setResult(null)
      notifications.show({ message: e?.response?.data?.detail || 'Could not run the report', color: 'red' })
    } finally {
      setLoading(false)
    }
  }

  const columns = useMemo(
    () => [
      { key: 'code', label: `${label} Code`, width: 270 },
      { key: 'name', label: `${label} Name`, width: 230 },
      { key: 'doc_type', label: 'Doc Type', width: 100 },
      { key: 'doc_no', label: 'Doc No', width: 130 },
      { key: 'doc_ref', label: 'Doc Ref', width: 120 },
      { key: 'narration', label: 'Narration', width: 220 },
      { key: 'doc_date', label: 'Doc Date', width: 110, render: (r) => d8(r.doc_date) },
      { key: 'due_date', label: 'Due Date', width: 110, render: (r) => d8(r.due_date) },
      { key: 'debit', label: 'Debit', width: 130, num: true, render: (r) => n2(r.debit) },
      { key: 'credit', label: 'Credit', width: 130, num: true, render: (r) => n2(r.credit) },
      { key: 'balance', label: 'Balance', width: 140, num: true, render: (r) => (r._kind === 'total' ? '' : drcr(r.balance)) },
    ],
    [label]
  )
  const rows = useMemo(() => {
    if (!result) return []
    const out = result.rows.map((r, i) =>
      r.kind === 'subtotal'
        ? { _kind: 'subtotal', _key: `s${i}`, code: `${r.code} SubTotal`, debit: r.debit, credit: r.credit, balance: r.balance }
        : { ...r, _key: i }
    )
    if (out.length) out.push({ _kind: 'total', _key: 'total', code: 'GrandTotal', debit: result.totals.debit, credit: result.totals.credit })
    return out
  }, [result])

  const period = `Ledger Date Range From ${dayjs(from).format('DD MMM YYYY')}  To  ${dayjs(to).format('DD MMM YYYY')}`

  return (
    <Stack gap="md" className="vt-rise">
      <PageHeader title={`${label} Ledger`} subtitle={`${label} postings with a running balance`} shortcuts={[]} />
      <Card withBorder p="md">
        <Stack gap="sm">
          <Group gap="md" align="flex-end" wrap="wrap">
            <DatePickerInput className="vt-field-required" label="From" valueFormat="DD/MM/YYYY" value={from} onChange={setFrom} w={160} />
            <DatePickerInput className="vt-field-required" label="To" valueFormat="DD/MM/YYYY" value={to} onChange={setTo} w={160} />
            <Button color="kumkum" leftSection={<Eye size={16} />} loading={loading} onClick={view}>View</Button>
          </Group>
          <Group gap="xl" wrap="wrap">
            <Checkbox color="kumkum" label={`Select ${label} Group`} checked={selGroup} onChange={(e) => { const on = e.currentTarget.checked; setSelGroup(on); setGroups([]); setOpen(on ? 'group' : null) }} />
            <Checkbox color="kumkum" label={`Select ${label}`} checked={selParty} onChange={(e) => { const on = e.currentTarget.checked; setSelParty(on); setPicked([]); setOpen(on ? 'party' : null) }} />
            {selGroup && groups.length > 0 && (
              <Group gap={6}><Text size="sm">{groups.length} group(s)</Text><Button variant="subtle" size="compact-sm" color="kumkum" onClick={() => setOpen('group')}>Change</Button></Group>
            )}
            {selParty && picked.length > 0 && (
              <Group gap={6}><Text size="sm">{picked.length} {label.toLowerCase()}(s)</Text><Button variant="subtle" size="compact-sm" color="kumkum" onClick={() => setOpen('party')}>Change</Button></Group>
            )}
          </Group>
        </Stack>
      </Card>

      <MultiSelectModal
        opened={open === 'party'}
        onClose={() => { setOpen(null); if (!picked.length) setSelParty(false) }}
        onApply={(ids) => { setPicked(ids); setOpen(null); if (!ids.length) setSelParty(false) }}
        title={`Select [Multiple] ${label}`}
        nameLabel={`${label} Name`}
        items={accounts.map((a) => ({ id: a.id, name: a.name }))}
        value={picked}
      />
      <MultiSelectModal
        opened={open === 'group'}
        onClose={() => { setOpen(null); if (!groups.length) setSelGroup(false) }}
        onApply={(ids) => { setGroups(ids); setOpen(null); if (!ids.length) setSelGroup(false) }}
        title={`Select [Multiple] ${label} Group`}
        nameLabel={`${label} Group`}
        items={groupList.map((g) => ({ id: g.id, name: g.name }))}
        value={groups}
      />

      <ScaleGrid
        columns={columns}
        rows={rows}
        loading={loading}
        onRowDoubleClick={(r) => (r._kind || !r.doc_id ? null : openDoc({ docType: r.doc_type, trnId: r.doc_id }))}
        emptyTitle={result ? 'No records' : 'Press View'}
        emptyHint={result ? 'Nothing was posted for these parties in this period.' : 'Choose the dates and press View.'}
        footer={result ? `${result.count} line(s) · double-click a line to open its document` : undefined}
      />

      <Group justify="space-between" wrap="wrap">
        <Group gap="sm">
          <ReportPrintButtons title={`${label} Ledger`} period={period} columns={columns} rows={rows} hotkey />
          <Button variant="light" color="kumkum" leftSection={<FileSpreadsheet size={16} />} disabled={!rows.length} onClick={() => downloadXls(`${label} Ledger.xls`, rows, columns.map((c) => ({ label: c.label, value: (r) => exportValue(c, r) })))}>Excel</Button>
        </Group>
        <Button variant="default" leftSection={<X size={16} />} onClick={() => navigate(-1)}>Close</Button>
      </Group>
    </Stack>
  )
}
