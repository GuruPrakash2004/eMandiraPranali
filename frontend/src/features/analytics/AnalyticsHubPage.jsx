import { Alert, Badge, Button, Group, Loader, Stack, Text, Title } from '@mantine/core'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { BarChart3, CloudUpload, Sparkles, TriangleAlert } from 'lucide-react'
import { useSearchParams } from 'react-router-dom'
import * as api from '../../api/endpoints/analytics'
import DashboardPanel from './dashboard/DashboardPanel'
import TransferPanel from './TransferPanel'

const errText = (e) => e?.response?.data?.detail || e?.message || 'Something went wrong'

const TABS = [
  { key: 'dashboard', label: 'Dashboard', icon: BarChart3 },
  { key: 'transfer', label: 'Transfer to Google Sheet', icon: CloudUpload, needsTransfer: true },
]

/**
 * Seva Analytics: the dashboard (drawn from a Google Sheet copy of this temple's data) and the transfer that fills the
 * sheet. Both are native screens served by this app's own API (/analytics/*); the sheet link, encryption, daily transfer
 * and access log are in Global Settings > Google Sheet Settings (ADMIN). The transfer is for ADMIN, or a role the
 * analytics settings allow; the server decides.
 */
export default function AnalyticsHubPage() {
  const qc = useQueryClient()
  const [params, setParams] = useSearchParams()
  const { data: me, isLoading, error } = useQuery({ queryKey: ['analytics-me'], queryFn: api.analyticsMe, staleTime: 0, refetchInterval: 60000 })

  const visible = TABS.filter((t) => !t.needsTransfer || me?.canTransfer)
  const active = visible.find((t) => t.key === params.get('tab')) || visible[0]
  const lastRun = me?.lastRun && Object.keys(me.lastRun).length ? me.lastRun : null
  const model = me?.model || {}

  return (
    <Stack gap="md" className="vt-rise">
      <Group justify="space-between" align="flex-end" wrap="wrap" gap="xs">
        <div>
          <Title order={2} style={{ letterSpacing: -0.4 }}>Seva Analytics</Title>
          <Text size="sm" c="dimmed">Seva income, popular sevas, festival calendar, donations and halls, from a Google Sheet copy of this temple&apos;s data.</Text>
        </div>
        <Group gap={6}>
          {me && <Badge variant="light" color={me.ready ? 'teal' : 'yellow'}>{me.ready ? 'Ready' : 'Not set up'}</Badge>}
          {lastRun && <Badge variant="light" color="gray">Last transfer: {lastRun.status === 'passed' ? 'passed' : lastRun.status} {lastRun.finished_on || lastRun.started_on}</Badge>}
          {model.trained_at && <Badge variant="light" color="gold" leftSection={<Sparkles size={12} aria-hidden />}>Recommendations from {model.rows} bookings</Badge>}
        </Group>
      </Group>

      {error && <Alert color="red" icon={<TriangleAlert size={16} />}>{errText(error)}</Alert>}
      {isLoading && <Loader size="sm" color="kumkum" />}

      {me && (
        <>
          {visible.length > 1 && (
            <Group gap="xs" role="tablist" aria-label="Seva Analytics">
              {visible.map((t) => (
                <Button key={t.key} role="tab" aria-selected={active?.key === t.key} size="sm" color="kumkum" variant={active?.key === t.key ? 'filled' : 'light'}
                  leftSection={<t.icon size={16} aria-hidden />} onClick={() => setParams(t.key === 'dashboard' ? {} : { tab: t.key })}>
                  {t.label}
                </Button>
              ))}
            </Group>
          )}
          {active?.key === 'transfer'
            ? <TransferPanel onDone={() => { qc.invalidateQueries({ queryKey: ['analytics-me'] }); qc.invalidateQueries({ queryKey: ['analytics-screen'] }) }} />
            : <DashboardPanel />}
        </>
      )}
    </Stack>
  )
}
