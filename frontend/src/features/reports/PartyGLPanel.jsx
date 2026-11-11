import { useEffect, useMemo, useState } from 'react'
import ReportPrintButtons from '../../components/ui/ReportPrint'
import { Button, Card, Checkbox, Group, Radio, Stack, Text } from '@mantine/core'
import MultiSelectModal from '../../components/ui/MultiSelectModal'
import { DatePickerInput } from '../../components/ui/AppDates'
import { useQuery } from '@tanstack/react-query'
import { Eye, FileSpreadsheet, Printer, X } from 'lucide-react'
import { notifications } from '@mantine/notifications'
import { useNavigate, useSearchParams } from 'react-router-dom'
import dayjs from 'dayjs'
import * as reportsApi from '../../api/endpoints/reports'
import ScaleGrid from '../../components/ui/ScaleGrid'
import { downloadXls } from '../../utils/xls'
import { isoDate } from '../../utils/format'
import { exportValue } from '../../utils/reportCells'
import useOpenDocument from '../../hooks/useOpenDocument'

const n2 = (v) => (v == null || v === '' ? '' : Number(v).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 }))
const drcr = (v, kind) => {
  if (v == null) return ''
  const a = Math.abs(Number(v))
  if (a < 0.005) return '0.00'
  const positiveIsDr = kind !== 'supplier'
  return `${n2(a)} ${Number(v) > 0 === positiveIsDr ? 'Dr' : 'Cr'}`
}

/**
 * General Ledger (legacy FrmRptAccGL): Summary or Detail, for Suppliers, Customers or Ledgers, optionally limited to
 * chosen accounts ("Select Multiple Accounts"), hiding accounts with a zero balance. Rendered on the scalable grid.
 */
export default function PartyGLPanel() {
  const navigate = useNavigate()
  const openDoc = useOpenDocument()
  const [from, setFrom] = useState(dayjs().month() >= 3 ? dayjs().month(3).startOf('month').toDate() : dayjs().subtract(1, 'year').month(3).startOf('month').toDate())
  const [to, setTo] = useState(new Date())
  const [mode, setMode] = useState('detail')
  const [searchParams] = useSearchParams()
  const [kind, setKind] = useState(['customer', 'supplier', 'ledger'].includes(searchParams.get('kind')) ? searchParams.get('kind') : 'supplier')
  const [multi, setMulti] = useState(false)
  const [picked, setPicked] = useState([])
  const [pickOpen, setPickOpen] = useState(false)
  const [hideZero, setHideZero] = useState(true)
  const [result, setResult] = useState(null)
  const [loading, setLoading] = useState(false)

  const { data: accounts = [] } = useQuery({ queryKey: ['party-gl-accounts', kind], queryFn: () => reportsApi.partyGlAccounts(kind) })
  useEffect(() => { setPicked([]); setResult(null) }, [kind, mode])

  async function view() {
    if (multi && picked.length === 0) return notifications.show({ message: 'Select the accounts', color: 'red' })
    setLoading(true)
    try {
      setResult({ ...(await reportsApi.runPartyGl({ kind, mode, from_date: isoDate(from), to_date: isoDate(to), ac_ids: multi ? picked.map(Number) : undefined, hide_zero: hideZero })), _kind: kind })
    } catch (e) {
      notifications.show({ message: e?.response?.data?.detail || 'Could not run the report', color: 'red' })
    } finally {
      setLoading(false)
    }
  }

  const label = { supplier: 'Supplier', customer: 'Customer', ledger: 'Ledger' }[kind]
  const columns = useMemo(
    () =>
      mode === 'summary'
        ? [
            { key: 'code', label: `${label} Code`, width: 270 },
            { key: 'group', label: `${label} Group`, width: 160 },
            { key: 'name', label: `${label} Name`, width: 260 },
            { key: 'op_bal', label: 'OP Balance', width: 140, num: true, render: (r) => drcr(r.op_bal, kind) },
            { key: 'dr', label: 'Dr. Amt', width: 130, num: true, render: (r) => n2(r.dr) },
            { key: 'cr', label: 'Cr. Amt', width: 130, num: true, render: (r) => n2(r.cr) },
            { key: 'balance', label: 'Balance', width: 140, num: true, render: (r) => drcr(r.balance, kind) },
          ]
        : [
            { key: 'code', label: `${label} Code`, width: 270 },
            { key: 'group', label: `${label} Group`, width: 150 },
            { key: 'name', label: `${label} Name`, width: 220 },
            { key: 'trn_date', label: 'Doc Date', width: 110, render: (r) => (r.trn_date ? dayjs(r.trn_date).format('DD-MMM-YYYY') : '') },
            { key: 'doc_type', label: 'Doc Type', width: 100 },
            { key: 'trn_no', label: 'Doc No.', width: 120 },
            { key: 'narration', label: 'Narration', width: 280 },
            { key: 'dr', label: 'Dr. Amt', width: 130, num: true, render: (r) => n2(r.dr) },
            { key: 'cr', label: 'Cr. Amt', width: 130, num: true, render: (r) => n2(r.cr) },
            { key: 'balance', label: 'Balance', width: 140, num: true, render: (r) => drcr(r.balance, kind) },
          ],
    [mode, kind, label]
  )
  const rows = useMemo(() => {
    if (!result) return []
    let out = result.rows.map((r, i) => ({ ...r, _key: i }))
    if (result.mode === 'detail') {
      // legacy Subtotal on the party column: a "Total- <party>" line after each party's postings
      const withTotals = []
      let sdr = 0
      let scr = 0
      out.forEach((r, i) => {
        withTotals.push(r)
        sdr += r.dr || 0
        scr += r.cr || 0
        if (!out[i + 1] || out[i + 1].code !== r.code) {
          withTotals.push({ _kind: 'subtotal', _key: `t${i}`, code: `Total- ${r.code}`, dr: sdr, cr: scr })
          sdr = 0
          scr = 0
        }
      })
      out = withTotals
    }
    if (out.length) {
      const bal = result.mode === 'detail' ? (result._kind === 'supplier' ? result.totals.cr - result.totals.dr : result.totals.dr - result.totals.cr) : result.totals.balance
      out.push({ _kind: 'total', _key: 'total', code: 'GrandTotal', ...(result.mode === 'summary' ? { op_bal: result.totals.op_bal } : {}), balance: bal, dr: result.totals.dr, cr: result.totals.cr })
    }
    return out
  }, [result])

  return (
    <Stack gap="md">
      <Card withBorder p="md">
        <Stack gap="sm">
          <Group gap="md" align="flex-end" wrap="wrap">
            <DatePickerInput className="vt-field-required" label="For the Period from" valueFormat="DD-MMM-YYYY" value={from} onChange={setFrom} w={160} />
            <DatePickerInput className="vt-field-required" label="To" valueFormat="DD-MMM-YYYY" value={to} onChange={setTo} w={160} />
          </Group>
          <Group gap="xl" wrap="wrap" align="center">
            <Radio.Group value={mode} onChange={setMode} aria-label="Report type">
              <Group gap="md"><Radio color="kumkum" value="detail" label="Detail" /><Radio color="kumkum" value="summary" label="Summary" /></Group>
            </Radio.Group>
            <Radio.Group value={kind} onChange={setKind} aria-label="Account type">
              <Group gap="md"><Radio color="kumkum" value="supplier" label="Supplier" /><Radio color="kumkum" value="customer" label="Customer" /><Radio color="kumkum" value="ledger" label="Ledger" /></Group>
            </Radio.Group>
            <Button color="kumkum" leftSection={<Eye size={16} />} loading={loading} onClick={view}>View</Button>
          </Group>
          <Checkbox color="kumkum" label="Select Multiple Accounts" checked={multi} onChange={(e) => { const on = e.currentTarget.checked; setMulti(on); setPicked([]); setPickOpen(on) }} />
          {multi && picked.length > 0 && (
            <Group gap="sm">
              <Text size="sm">{picked.length} {label.toLowerCase()} account(s) selected</Text>
              <Button variant="subtle" size="compact-sm" color="kumkum" onClick={() => setPickOpen(true)}>Change</Button>
            </Group>
          )}
          <MultiSelectModal
            opened={pickOpen}
            onClose={() => { setPickOpen(false); if (!picked.length) setMulti(false) }}
            onApply={(ids) => { setPicked(ids); setPickOpen(false); if (!ids.length) setMulti(false) }}
            title={`Select [Multiple] ${label}`}
            nameLabel={`${label} Name`}
            groupLabel={`${label} Group`}
            items={accounts.map((a) => ({ id: a.id, name: a.name, group: a.grp }))}
            value={picked}
          />
        </Stack>
      </Card>

      <ScaleGrid columns={columns} rows={rows} loading={loading} onRowDoubleClick={(r) => (result?.mode === 'detail' && !r._kind && r.doc_id ? openDoc({ docType: r.doc_type, trnId: r.doc_id }) : null)} emptyTitle={result ? 'No records' : 'Press View'} emptyHint={result ? 'Nothing was posted for these accounts in this period.' : 'Choose the options and press View.'} footer={result ? `${result.count} line(s)${result.mode === 'detail' ? ' · double-click a line to open its document' : ''}` : undefined} />

      <Group justify="space-between" wrap="wrap">
        <Group gap="sm">
          <ReportPrintButtons title="General Ledger" period={`Period From ${dayjs(from).format('DD/MM/YYYY')} To ${dayjs(to).format('DD/MM/YYYY')}`} columns={columns} rows={rows} hotkey />
          <Button variant="light" color="kumkum" leftSection={<FileSpreadsheet size={16} />} disabled={!rows.length} onClick={() => downloadXls('General Ledger.xls', rows, columns.map((c) => ({ label: c.label, value: (r) => exportValue(c, r) })))}>Excel</Button>
          <Checkbox color="kumkum" label="Do Not Show the Party having Zero value" checked={hideZero} onChange={(e) => setHideZero(e.currentTarget.checked)} />
        </Group>
        <Button variant="default" leftSection={<X size={16} />} onClick={() => navigate(-1)}>Close</Button>
      </Group>
    </Stack>
  )
}
