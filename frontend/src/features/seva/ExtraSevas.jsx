import { useState } from 'react'
import { ActionIcon, Badge, Button, Card, Group, Table, Text, Title } from '@mantine/core'
import dayjs from 'dayjs'
import { useQuery } from '@tanstack/react-query'
import { Plus, X } from 'lucide-react'
import * as metaApi from '../../api/endpoints/meta'
import * as mastersApi from '../../api/endpoints/masters'
import MultiSelectModal from '../../components/ui/MultiSelectModal'
import { useConfirm } from '../../components/ui/ConfirmProvider'
import { formatINR } from '../../utils/format'

/**
 * "More sevas for this devotee": every seva added here becomes its own bill, sharing the devotee, Sannidhi, dates and
 * payment of the entry. Add opens a checklist (the Seva field's own live lookup, UtlDocDsgrFlds); the picked ones are
 * listed in a table with the Seva master's rate, exactly what the server will charge.
 *
 *   mode      - 'new'  : the picks are kept in `value` and saved with the entry
 *               'view' : read-only list of the bills saved together with the open bill (`saved`)
 *   value     - [{ id, label, rate }]  (new mode; rate is null while it loads)
 *   onChange  - receives a function (updater) or an array, like a setState
 *   saved     - [{ SEVAID, PrintSEVANO, SvaID, SEVANAME, TotalAmt }]
 *   blockedWhy- text shown (and Add disabled) while something stops extra sevas, e.g. split payment is on
 */
export default function ExtraSevas({ docId, sevaMasterDocId, mainId, ctx, mode = 'new', value = [], onChange, daysCount = 1, saved = [], onOpenBill, blockedWhy = '' }) {
  const confirm = useConfirm()
  const [open, setOpen] = useState(false)
  const canAdd = mode === 'new' && !blockedWhy
  const { data: found = [] } = useQuery({
    queryKey: ['lookup', docId, 'SVAID', '', ctx || null, 'extra-all'],
    queryFn: () => metaApi.getLookup(docId, 'SVAID', '', ctx),
    enabled: open,
    staleTime: 30_000,
  })

  const taken = new Set([String(mainId), ...(mode === 'new' ? value.map((v) => String(v.id)) : saved.map((s) => String(s.SvaID)))])
  const items = found.filter((o) => !taken.has(String(o.value))).map((o) => ({ id: String(o.value), name: String(o.label ?? '') }))

  function applyNew(ids) {
    const labels = Object.fromEntries(items.map((i) => [i.id, i.name]))
    onChange((cur) => [...cur, ...ids.map((id) => ({ id: Number(id), label: labels[id] || id, rate: null }))])
    ids.forEach((id) => {
      mastersApi
        .getMasterRow(sevaMasterDocId, id)
        .then((row) => onChange((cur) => cur.map((v) => (String(v.id) === id ? { ...v, rate: Number(row?.AMT) || 0 } : v))))
        .catch(() => onChange((cur) => cur.map((v) => (String(v.id) === id ? { ...v, rate: 0 } : v))))
    })
  }

  async function onApply(ids) {
    setOpen(false)
    if (!ids.length) return
    applyNew(ids)
  }

  async function remove(v) {
    if (!(await confirm({ title: 'Remove this seva?', message: `${v.label} will not be saved with this entry.`, confirmLabel: 'Remove' }))) return
    onChange((cur) => cur.filter((x) => x.id !== v.id))
  }

  const rows = value.map((v) => ({ key: v.id, name: v.label, rate: v.rate, amount: v.rate === null ? null : v.rate * daysCount, remove: () => remove(v) }))
  const total = rows.reduce((n, r) => n + (Number(r.amount) || 0), 0)
  const live = saved.filter((s) => String(s.Cancelled || 'N').toUpperCase() !== 'Y')
  const savedTotal = live.reduce((n, s) => n + (Number(s.TotalAmt) || 0), 0)
  const fmt = (d) => dayjs(d).format('DD/MM/YYYY')
  const datesText = (s) => {
    const n = Number(s.NoOfdays) || 0
    if (!s.FirstDate) return n ? `${n} date${n > 1 ? 's' : ''}` : ''
    return n > 1 ? `${n} dates · ${dayjs(s.FirstDate).format('DD/MM')} – ${dayjs(s.LastDate).format('DD/MM')}` : fmt(s.FirstDate)
  }
  const statusBadge = (s) => {
    const yes = (v) => String(v || 'N').trim().toUpperCase() === 'Y'
    if (yes(s.Cancelled)) return <Badge color="red" variant="light">Cancelled</Badge>
    if (s.auth_req) return yes(s.Authorised) ? <Badge color="green" variant="light">Authorised</Badge> : <Badge color="orange" variant="light">Not authorised</Badge>
    return null
  }

  return (
    <Card withBorder p="lg">
      <Group justify="space-between" align="flex-start" mb="sm" wrap="nowrap">
        <div>
          <Title order={4} mb={2}>More sevas for this devotee</Title>
          <Text size="xs" c="dimmed">
            {mode === 'new'
              ? blockedWhy || 'Each seva you add here is saved as its own bill (own bill no and receipt), with the same devotee, dates and payment as above.'
              : 'The other bills saved together with this one. Click a row to open that bill.'}
          </Text>
        </div>
        {mode === 'new' && (
          <Button color="kumkum" variant="light" leftSection={<Plus size={16} />} onClick={() => setOpen(true)} disabled={!canAdd}>
            Add
          </Button>
        )}
      </Group>

      {mode !== 'new' ? (
        saved.length === 0 ? (
          <Text size="sm" c="dimmed">No other sevas were saved with this bill.</Text>
        ) : (
          <Table.ScrollContainer minWidth={640}>
            <Table withRowBorders highlightOnHover>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Bill no</Table.Th>
                  <Table.Th>Seva</Table.Th>
                  <Table.Th>Dates</Table.Th>
                  <Table.Th>Paid by</Table.Th>
                  <Table.Th>Receipt</Table.Th>
                  <Table.Th ta="right">Amount</Table.Th>
                  <Table.Th>Status</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {saved.map((s) => {
                  const cancelled = String(s.Cancelled || 'N').toUpperCase() === 'Y'
                  return (
                    <Table.Tr key={s.SEVAID} onClick={() => onOpenBill?.(s.SEVAID)} style={{ cursor: 'pointer', opacity: cancelled ? 0.6 : 1 }}>
                      <Table.Td className="vt-num" fw={600}>{s.PrintSEVANO || s.SEVANO}</Table.Td>
                      <Table.Td>{s.SEVANAME}</Table.Td>
                      <Table.Td>{datesText(s)}</Table.Td>
                      <Table.Td>{s.SplitModes ? `${s.SplitModes} (split)` : s.PAYMENT}</Table.Td>
                      <Table.Td className="vt-num">{s.ReceiptNo || '-'}</Table.Td>
                      <Table.Td ta="right" className="vt-num" style={cancelled ? { textDecoration: 'line-through' } : undefined}>{formatINR(Number(s.TotalAmt) || 0)}</Table.Td>
                      <Table.Td>{statusBadge(s)}</Table.Td>
                    </Table.Tr>
                  )
                })}
                <Table.Tr>
                  <Table.Td colSpan={5} ta="right" fw={600}>Total of the other bills</Table.Td>
                  <Table.Td ta="right" fw={700} className="vt-num">{formatINR(savedTotal)}</Table.Td>
                  <Table.Td />
                </Table.Tr>
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        )
      ) : rows.length === 0 ? (
        <Text size="sm" c="dimmed">No extra sevas added.</Text>
      ) : (
        <Table withRowBorders>
          <Table.Thead>
            <Table.Tr>
              <Table.Th w={40}>#</Table.Th>
              <Table.Th>Seva</Table.Th>
              <Table.Th ta="right">Rate</Table.Th>
              <Table.Th ta="right">Amount</Table.Th>
              <Table.Th w={44} />
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {rows.map((r, i) => (
              <Table.Tr key={r.key}>
                <Table.Td>{i + 1}</Table.Td>
                <Table.Td>{r.name}</Table.Td>
                <Table.Td ta="right" className="vt-num" c={r.rate === 0 ? 'red' : undefined}>
                  {r.rate === null ? '...' : r.rate === 0 ? 'No rate set' : formatINR(r.rate)}
                </Table.Td>
                <Table.Td ta="right" className="vt-num">{r.amount === null ? '...' : formatINR(r.amount)}</Table.Td>
                <Table.Td>
                  <ActionIcon variant="subtle" color="red" aria-label={`Remove ${r.name}`} onClick={r.remove}>
                    <X size={16} />
                  </ActionIcon>
                </Table.Td>
              </Table.Tr>
            ))}
            <Table.Tr>
              <Table.Td colSpan={3} ta="right" fw={600}>Total</Table.Td>
              <Table.Td ta="right" fw={700} className="vt-num">{formatINR(total)}</Table.Td>
              <Table.Td />
            </Table.Tr>
          </Table.Tbody>
        </Table>
      )}

      <MultiSelectModal opened={open} onClose={() => setOpen(false)} onApply={onApply} title="Add more sevas" items={items} nameLabel="Seva" />
    </Card>
  )
}
