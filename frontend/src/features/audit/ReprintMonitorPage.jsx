import { useState } from 'react'
import { Alert, Badge, Button, Card, Group, Stack, Table, Text, Title } from '@mantine/core'
import { DateInput } from '../../components/ui/AppDates'
import { AlertTriangle, RefreshCw, Settings } from 'lucide-react'
import { useQuery } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import dayjs from 'dayjs'
import * as auditApi from '../../api/endpoints/audit'
import { useAuth } from '../../hooks/useAuth'
import EmptyState from '../../components/ui/EmptyState'
import { PageHeader } from '../../components/ui/EntryParts'

/**
 * Reprint Monitor (ADMIN only) — fraud control: a cashier who reprints an already-saved bill and hands the duplicate
 * slip to a different devotee pockets the cash for a "new" booking that was never entered. Every print is counted
 * (app/print/print_log.py), copies beyond the first come out of the printer stamped "DUPLICATE COPY #n"
 * (app/print/print_mark.py), and this page says in plain sentences who did what — not a raw log table.
 * Turned on/off in Global Settings > Other Settings > Reprint Monitoring.
 */
export default function ReprintMonitorPage() {
  const navigate = useNavigate()
  const { user } = useAuth()
  const isAdmin = user?.user_code?.toUpperCase() === 'ADMIN'

  const [fromDate, setFromDate] = useState(dayjs().subtract(7, 'day').toDate())
  const [toDate, setToDate] = useState(new Date())

  const { data, isFetching, refetch, error } = useQuery({
    queryKey: ['print-audit-summary', dayjs(fromDate).format('YYYY-MM-DD'), dayjs(toDate).format('YYYY-MM-DD')],
    queryFn: () => auditApi.getPrintAuditSummary({ from_date: dayjs(fromDate).format('YYYY-MM-DD'), to_date: dayjs(toDate).format('YYYY-MM-DD') }),
    enabled: isAdmin,
  })

  if (!isAdmin) {
    return <EmptyState icon={AlertTriangle} title="ADMIN only" hint="Only the ADMIN user can see the Reprint Monitor." />
  }
  if (error) {
    return <EmptyState icon={AlertTriangle} title="Could not load" hint={error?.response?.data?.detail || 'Try again in a moment.'} />
  }

  return (
    <Stack gap="lg" className="vt-rise">
      <PageHeader
        title="Reprint Monitor"
        subtitle="Every print is counted; a duplicate slip is stamped and shows up here — in plain language, not a log."
        right={
          <Group gap="xs">
            <DateInput label="From" value={fromDate} onChange={(v) => v && setFromDate(v)} w={150} />
            <DateInput label="To" value={toDate} onChange={(v) => v && setToDate(v)} w={150} />
            <Button variant="default" leftSection={<RefreshCw size={16} />} onClick={() => refetch()} loading={isFetching} mt={22}>
              Refresh
            </Button>
            <Button variant="light" color="kumkum" leftSection={<Settings size={16} />} mt={22} onClick={() => navigate('/settings/admin-master?tab=global-settings')}>
              Settings
            </Button>
          </Group>
        }
      />

      {data && !data.enabled && (
        <Alert color="yellow" icon={<AlertTriangle size={16} />} title="Reprint monitoring is turned off">
          Nothing is being counted or stamped right now. Switch it on in Global Settings → Other Settings → Reprint Monitoring.
        </Alert>
      )}
      {data && data.enabled && !data.available && (
        <Alert color="yellow" icon={<AlertTriangle size={16} />} title="Not available on this database">
          The print-log table could not be created here (the login may lack CREATE rights). Printing itself is unaffected.
        </Alert>
      )}

      {data?.enabled && data?.available && (
        <>
          <Card withBorder p="lg" style={data.attention.length ? { borderColor: 'var(--mantine-color-red-5)' } : undefined}>
            <Group justify="space-between" mb="sm">
              <Title order={4}>Needs attention</Title>
              {data.attention.length > 0 && <Badge color="red" size="lg">{data.attention.length}</Badge>}
            </Group>
            {data.attention.length === 0 ? (
              <Text size="sm" c="dimmed">No bill was printed an unusual number of times in this period.</Text>
            ) : (
              <Table.ScrollContainer minWidth={600}>
                <Table highlightOnHover>
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Bill</Table.Th>
                      <Table.Th>Devotee</Table.Th>
                      <Table.Th>Amount</Table.Th>
                      <Table.Th>Printed</Table.Th>
                      <Table.Th>Last by</Table.Th>
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {data.attention.map((r) => (
                      <Table.Tr key={`${r.doc_id}-${r.record_id}`}>
                        <Table.Td className="vt-num">{r.bill_no || `#${r.record_id}`}</Table.Td>
                        <Table.Td>{r.party_name || '—'}</Table.Td>
                        <Table.Td>{r.amount != null ? `₹${Number(r.amount).toLocaleString('en-IN')}` : '—'}</Table.Td>
                        <Table.Td>
                          <Badge color="red" variant="light">{r.copies}× ({r.extra_copies} extra)</Badge>
                        </Table.Td>
                        <Table.Td>{(r.last_by || '').toUpperCase() || '—'}</Table.Td>
                      </Table.Tr>
                    ))}
                  </Table.Tbody>
                </Table>
              </Table.ScrollContainer>
            )}
          </Card>

          <Card withBorder p="lg">
            <Title order={4} mb="sm">In words</Title>
            {data.sentences.length === 0 ? (
              <Text size="sm" c="dimmed">Nothing to report for this period.</Text>
            ) : (
              <Stack gap={6}>
                {data.sentences.map((s, i) => (
                  <Text key={i} size="sm" dangerouslySetInnerHTML={{ __html: s.replace(/\*\*(.+?)\*\*/g, '<b>$1</b>') }} />
                ))}
              </Stack>
            )}
          </Card>

          <Card withBorder p="lg">
            <Title order={4} mb="sm">By cashier</Title>
            {data.by_user.length === 0 ? (
              <Text size="sm" c="dimmed">No prints recorded for this period.</Text>
            ) : (
              <Table.ScrollContainer minWidth={500}>
                <Table highlightOnHover>
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Cashier</Table.Th>
                      <Table.Th>Bills</Table.Th>
                      <Table.Th>Slips printed</Table.Th>
                      <Table.Th>Extra copies</Table.Th>
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {data.by_user.map((r) => (
                      <Table.Tr key={r.user_code || '-'}>
                        <Table.Td>{(r.user_code || 'Unknown').toUpperCase()}</Table.Td>
                        <Table.Td>{r.bills}</Table.Td>
                        <Table.Td>{r.slips}</Table.Td>
                        <Table.Td>{r.extra_copies > 0 ? <Badge color="red" variant="light">{r.extra_copies}</Badge> : <Text size="sm" c="dimmed">0</Text>}</Table.Td>
                      </Table.Tr>
                    ))}
                  </Table.Tbody>
                </Table>
              </Table.ScrollContainer>
            )}
          </Card>
        </>
      )}
    </Stack>
  )
}
