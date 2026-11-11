import { useMemo, useState } from 'react'
import { Alert, Button, Card, Checkbox, Group, NumberInput, Radio, SegmentedControl, Stack, Text } from '@mantine/core'
import MultiSelectModal from '../../components/ui/MultiSelectModal'
import { DatePickerInput } from '../../components/ui/AppDates'
import { useQuery } from '@tanstack/react-query'
import { Eye, FileSpreadsheet, Printer, X } from 'lucide-react'
import { notifications } from '@mantine/notifications'
import { useNavigate, useSearchParams } from 'react-router-dom'
import dayjs from 'dayjs'
import * as tradeApi from '../../api/endpoints/tradeReports'
import * as reportsApi from '../../api/endpoints/reports'
import ScaleGrid from '../../components/ui/ScaleGrid'
import { PageHeader } from '../../components/ui/EntryParts'
import { downloadXls } from '../../utils/xls'
import { isoDate } from '../../utils/format'
import { exportValue } from '../../utils/reportCells'
import ReportPrintButtons from '../../components/ui/ReportPrint'
import useOpenDocument from '../../hooks/useOpenDocument'

const n2 = (v) => (v == null ? '' : Number(v).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 }))
const bal = (v) => (Number(v) < 0 ? <span style={{ color: 'var(--mantine-color-red-7)', fontWeight: 700 }}>{n2(v)}</span> : n2(v)) // legacy colours a negative balance
const d8 = (v) => (v ? dayjs(v).format('DD-MMM-YYYY') : '')

/**
 * Customer / Supplier Outstanding (legacy FrmRptAccOSBillWise). Summary: opening balance, period debit and credit, and
 * balance per party (receivable lists customers who owe, payable suppliers we owe). Detailed: the bill-wise pending
 * list as on the To date (runs the client's own mSP_RptAccBillWisePend_* procedure). Optionally limited to chosen
 * parties, hiding balances at or below an amount.
 */
export default function PartyOutstandingPage() {
  const navigate = useNavigate()
  const openDoc = useOpenDocument()
  const [params] = useSearchParams()
  const [party, setParty] = useState(params.get('party') === 'S' ? 'S' : 'C')
  const [mode, setMode] = useState('summary')
  const fyStart = dayjs().month() >= 3 ? dayjs().month(3).startOf('month').toDate() : dayjs().subtract(1, 'year').month(3).startOf('month').toDate()
  const [from, setFrom] = useState(fyStart)
  const [to, setTo] = useState(new Date())
  const [minAmount, setMinAmount] = useState(0)
  const [showAll, setShowAll] = useState(false)
  const [selParty, setSelParty] = useState(false)
  const [selGroup, setSelGroup] = useState(false)
  const [groupPicked, setGroupPicked] = useState([])
  const [pickKind, setPickKind] = useState(null) // 'party' | 'group'
  const [picked, setPicked] = useState([])
  const [result, setResult] = useState(null)
  const [loading, setLoading] = useState(false)

  const receivable = party === 'C'
  const name = receivable ? 'Customer' : 'Supplier'
  const { data: accounts = [] } = useQuery({ queryKey: ['party-gl-accounts', receivable ? 'customer' : 'supplier'], queryFn: () => reportsApi.partyGlAccounts(receivable ? 'customer' : 'supplier') })

  const { data: groupList = [] } = useQuery({ queryKey: ['party-ledger-groups', receivable ? 'customer' : 'supplier'], queryFn: () => reportsApi.partyLedgerGroups(receivable ? 'customer' : 'supplier') })

  async function view() {
    if (selParty && picked.length === 0) return notifications.show({ message: `Select the ${name.toLowerCase()}(s)`, color: 'red' })
    setLoading(true)
    try {
      const ac_ids = selParty ? picked.join(',') : undefined
      const group_ids = selGroup && groupPicked.length ? groupPicked.join(',') : undefined
      const r =
        mode === 'summary'
          ? await tradeApi.getPartyOutstanding({ party, from_date: isoDate(from), to_date: isoDate(to), receivable, min_amount: Number(minAmount) || 0, show_all_nonzero: showAll, ac_ids, group_ids })
          : await tradeApi.getPartyOutstandingDetail({ party, to_date: isoDate(to), ac_ids, group_ids })
      setResult({ ...r, _mode: mode, _name: name })
    } catch (e) {
      setResult(null)
      notifications.show({ message: e?.response?.data?.detail || 'Could not run the report', color: 'red' })
    } finally {
      setLoading(false)
    }
  }

  const columns = useMemo(
    () =>
      result?._mode === 'detail'
        ? [
            { key: 'party_code', label: `${result._name} Code`, width: 260 },
            { key: 'party_name', label: `${result._name} Name`, width: 240 },
            { key: 'doc_type', label: 'Doc Type', width: 100 },
            { key: 'trn_no', label: 'Doc No', width: 130 },
            { key: 'doc_ref', label: 'Doc Ref', width: 130 },
            { key: 'trn_date', label: 'Doc Date', width: 110, render: (r) => d8(r.trn_date) },
            { key: 'due_date', label: 'Due Date', width: 110, render: (r) => d8(r.due_date) },
            { key: 'doc_amt', label: 'Doc Amt', width: 120, num: true, render: (r) => n2(r.doc_amt) },
            { key: 'rcvd_amt', label: 'Rcvd Amt', width: 120, num: true, render: (r) => n2(r.rcvd_amt) },
            { key: 'balance', label: 'Balance', width: 130, num: true, render: (r) => bal(r.balance) },
          ]
        : [
            { key: 'party_code', label: `${name} Code`, width: 180 },
            { key: 'party_name', label: `${name} Name`, width: 280 },
            { key: 'opening', label: 'Opening Balance', width: 150, num: true, render: (r) => n2(r.opening) },
            { key: 'debit', label: 'Debit', width: 130, num: true, render: (r) => n2(r.debit) },
            { key: 'credit', label: 'Credit', width: 130, num: true, render: (r) => n2(r.credit) },
            { key: 'balance', label: 'Balance', width: 150, num: true, render: (r) => bal(r.balance) },
          ],
    [result, name]
  )
  const rows = useMemo(() => {
    if (!result) return []
    const base = result.rows.map((r, i) => ({ ...r, _key: i }))
    if (!base.length) return base
    const keys = result._mode === 'detail' ? ['doc_amt', 'rcvd_amt', 'balance'] : ['opening', 'debit', 'credit', 'balance']
    const sum = (list) => Object.fromEntries(keys.map((k) => [k, list.reduce((t, r) => t + (r[k] || 0), 0)]))
    let lines = base
    if (result._mode === 'detail') {
      // legacy Subtotal on the party column: "Total- <party>" after each party's bills
      lines = []
      base.forEach((r, i) => {
        lines.push(r)
        if (!base[i + 1] || base[i + 1].party_code !== r.party_code) lines.push({ _kind: 'subtotal', _key: `t${i}`, party_code: `Total- ${r.party_code}`, ...sum(base.filter((x) => x.party_code === r.party_code)) })
      })
    }
    return [...lines, { _kind: 'total', _key: 'total', party_code: 'GrandTotal', ...sum(base) }]
  }, [result])

  return (
    <Stack gap="md" className="vt-rise">
      <PageHeader title={`${name} Wise Outstanding`} subtitle="Opening balance, period debit and credit, and what is still due" shortcuts={[]} />
      <Card withBorder p="md">
        <Stack gap="sm">
          <Group gap="xl" wrap="wrap" align="center">
            <Radio.Group value={mode} onChange={setMode} aria-label="Report type">
              <Group gap="md"><Radio color="kumkum" value="summary" label="Summary" /><Radio color="kumkum" value="detail" label="Detailed" /></Group>
            </Radio.Group>
            <SegmentedControl value={party} onChange={(v) => { setParty(v); setPicked([]); setResult(null) }} data={[{ label: 'Receivable (customers)', value: 'C' }, { label: 'Payable (suppliers)', value: 'S' }]} />
          </Group>
          <Group gap="md" align="flex-end" wrap="wrap">
            {mode === 'summary' && <DatePickerInput className="vt-field-required" label="For the Period from" valueFormat="DD-MMM-YYYY" value={from} onChange={setFrom} w={160} />}
            <DatePickerInput className="vt-field-required" label={mode === 'summary' ? 'To' : 'As on'} valueFormat="DD-MMM-YYYY" value={to} onChange={setTo} w={160} />
            <Button color="kumkum" leftSection={<Eye size={16} />} loading={loading} onClick={view}>View</Button>
          </Group>
          <Group gap="lg" wrap="wrap" align="flex-end">
            <Checkbox color="kumkum" label={`Select ${name}`} checked={selParty} onChange={(e) => { const on = e.currentTarget.checked; setSelParty(on); setPicked([]); setPickKind(on ? 'party' : null) }} />
            <Checkbox color="kumkum" label={`Select ${name} Group`} checked={selGroup} onChange={(e) => { const on = e.currentTarget.checked; setSelGroup(on); setGroupPicked([]); setPickKind(on ? 'group' : null) }} />
            {mode === 'summary' && <Checkbox color="kumkum" label="Show Excess also" checked={showAll} onChange={(e) => setShowAll(e.currentTarget.checked)} />}
            {mode === 'summary' && <NumberInput label="Omit outstanding Amt less than or equal to" value={minAmount} onChange={setMinAmount} decimalScale={2} disabled={showAll} hideControls w={260} />}
          </Group>
          {selParty && picked.length > 0 && (
            <Group gap="sm"><Text size="sm">{picked.length} {name.toLowerCase()}(s) selected</Text><Button variant="subtle" size="compact-sm" color="kumkum" onClick={() => setPickKind('party')}>Change</Button></Group>
          )}
          {selGroup && groupPicked.length > 0 && (
            <Group gap="sm"><Text size="sm">{groupPicked.length} group(s) selected</Text><Button variant="subtle" size="compact-sm" color="kumkum" onClick={() => setPickKind('group')}>Change</Button></Group>
          )}
          <MultiSelectModal
            opened={pickKind === 'group'}
            onClose={() => { setPickKind(null); if (!groupPicked.length) setSelGroup(false) }}
            onApply={(ids) => { setGroupPicked(ids); setPickKind(null); if (!ids.length) setSelGroup(false) }}
            title={`Select [Multiple] ${name} Group`}
            nameLabel={`${name} Group`}
            items={groupList.map((g) => ({ id: g.id, name: g.name }))}
            value={groupPicked}
          />
          <MultiSelectModal
            opened={pickKind === 'party'}
            onClose={() => { setPickKind(null); if (!picked.length) setSelParty(false) }}
            onApply={(ids) => { setPicked(ids); setPickKind(null); if (!ids.length) setSelParty(false) }}
            title={`Select [Multiple] ${name}`}
            nameLabel={`${name} Name`}
            groupLabel={`${name} Group`}
            items={accounts.map((a) => ({ id: a.id, name: a.name, group: a.grp }))}
            value={picked}
          />
        </Stack>
      </Card>

      {result && result.rows.length === 0 && !loading && <Alert color="gray" variant="light">No {name.toLowerCase()} outstanding. This database has no {name.toLowerCase()} accounts with postings for these options.</Alert>}
      <ScaleGrid columns={columns} rows={rows} loading={loading} onRowDoubleClick={(r) => (result?._mode === 'detail' && !r._kind ? openDoc({ docType: r.doc_type, trnNo: r.trn_no }) : null)} emptyTitle={result ? `No ${name.toLowerCase()} outstanding` : 'Press View'} emptyHint={result ? undefined : 'Choose the options and press View.'} />

      <Group justify="space-between">
        <Group gap="sm">
          <ReportPrintButtons title={`${name} Wise Outstanding`} period={`Period From ${dayjs(from).format('DD/MM/YYYY')} To ${dayjs(to).format('DD/MM/YYYY')}`} columns={columns} rows={rows} hotkey />
          <Button variant="light" color="kumkum" leftSection={<FileSpreadsheet size={16} />} disabled={!rows.length} onClick={() => downloadXls(`${name} Outstanding.xls`, rows, columns.map((c) => ({ label: c.label, value: (r) => exportValue(c, r) })))}>Excel</Button>
        </Group>
        <Button variant="default" leftSection={<X size={16} />} onClick={() => navigate(-1)}>Close</Button>
      </Group>
    </Stack>
  )
}
