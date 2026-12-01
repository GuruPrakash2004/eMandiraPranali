import { useCallback, useEffect, useRef, useState } from 'react'
import { Alert, Badge, Button, Group, Loader, Stack, Text, Title, useComputedColorScheme } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { BarChart3, CloudUpload, Sparkles, TriangleAlert } from 'lucide-react'
import { useSearchParams } from 'react-router-dom'
import * as api from '../../api/endpoints/analytics'

const errText = (e) => e?.response?.data?.detail || e?.message || 'Something went wrong'

const TABS = [
  { key: 'dashboard', label: 'Dashboard', page: '/', icon: BarChart3 },
  { key: 'transfer', label: 'Transfer to Google Sheet', page: '/transfer', icon: CloudUpload, admin: true },
]

/**
 * Seva Analytics. The dashboard, the Google Sheet transfer and its settings are a separate small service
 * (backend/analytics_service/, forwarded at /analytics). They are shown here, inside e-Mandira's own header and menu:
 * each tab asks the backend for a one-time sign-in link (embed=1, so the module leaves out its own header) and loads it
 * in the frame below. Transfer is ADMIN only; the settings are in Global Settings > Other Settings (also enforced on the server and in the module).
 */
export default function AnalyticsHubPage() {
  const scheme = useComputedColorScheme('light')
  const [params, setParams] = useSearchParams()
  const { data, isLoading } = useQuery({ queryKey: ['analytics-status'], queryFn: api.analyticsStatus, staleTime: 0, refetchInterval: 30000 })
  const [src, setSrc] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const ready = data?.configured && data?.reachable
  const visible = TABS.filter((t) => !t.admin || data?.is_admin)
  const active = visible.find((t) => t.key === params.get('tab')) || visible[0]
  const info = data?.info || {}
  const lastRun = info.lastRun && Object.keys(info.lastRun).length ? info.lastRun : null
  const model = info.model || {}

  const load = useCallback(async (tab) => {
    setBusy(true)
    setError('')
    try {
      const { url } = await api.analyticsLink(tab.page, scheme, true)
      setSrc(url)
    } catch (e) {
      setError(errText(e))
      setBusy(false)
    }
  }, [scheme])

  // The frame moved itself to another tab's page (closing the Transfer popup returns it to the dashboard): the tab buttons
  // follow it, and the sign-in link is not asked for again because the frame is already signed in.
  const movedByFrame = useRef('')
  useEffect(() => {
    const onMessage = (e) => {
      if (e.origin !== window.location.origin || e.data?.type !== 'md-closed') return
      const tab = TABS.find((t) => t.key === e.data.to)
      if (!tab) return
      movedByFrame.current = tab.key
      setParams(tab.key === 'dashboard' ? {} : { tab: tab.key })
    }
    window.addEventListener('message', onMessage)
    return () => window.removeEventListener('message', onMessage)
  }, [setParams])

  // load the chosen tab once the service is known to be up, and again when the tab changes
  useEffect(() => {
    if (movedByFrame.current === active?.key) { movedByFrame.current = ''; return }
    if (ready && active) load(active)
  }, [ready, active?.key]) // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <Stack gap="md" className="vt-rise">
      <Group justify="space-between" align="flex-end" wrap="wrap" gap="xs">
        <div>
          <Title order={2} style={{ letterSpacing: -0.4 }}>Seva Analytics</Title>
          <Text size="sm" c="dimmed">Seva income, popular sevas, festival calendar, donations and halls, from a Google Sheet copy of this temple&apos;s data.</Text>
        </div>
        <Group gap={6}>
          <Badge variant="light" color={ready ? 'teal' : 'red'}>{isLoading ? '...' : !data?.configured ? 'Not set up' : data?.reachable ? 'Running' : 'Not running'}</Badge>
          {lastRun && <Badge variant="light" color="gray">Last transfer: {lastRun.status === 'passed' ? 'passed' : lastRun.status} {lastRun.finished_on || lastRun.started_on}</Badge>}
          {model.trained_at && <Badge variant="light" color="gold" leftSection={<Sparkles size={12} aria-hidden />}>Recommendations from {model.rows} bookings</Badge>}
        </Group>
      </Group>

      {error && <Alert color="red" icon={<TriangleAlert size={16} />}>{error}</Alert>}
      {!isLoading && !ready && (
        <Alert color="yellow" icon={<TriangleAlert size={16} />} title="Seva Analytics is not available yet">
          {!data?.configured
            ? 'Set MD_LINK_SECRET in backend/.env (the same text as backend/analytics_service/secrets/link-secret) and restart the backend.'
            : 'Start the analytics service (backend/analytics_service, port 8765), or ask an administrator to.'}
        </Alert>
      )}

      {ready && (
        <>
          <Group gap="xs" role="tablist" aria-label="Seva Analytics">
            {visible.map((t) => (
              <Button
                key={t.key}
                role="tab"
                aria-selected={active?.key === t.key}
                size="sm"
                color="kumkum"
                variant={active?.key === t.key ? 'filled' : 'light'}
                leftSection={<t.icon size={16} aria-hidden />}
                onClick={() => setParams(t.key === 'dashboard' ? {} : { tab: t.key })}
              >
                {t.label}
              </Button>
            ))}
            {busy && <Loader size="xs" color="kumkum" />}
          </Group>
          <div style={{ border: '1px solid var(--vt-line)', borderRadius: 16, overflow: 'hidden', background: 'var(--vt-sandal)', minHeight: 520 }}>
            {src && (
              <iframe
                title={`Seva Analytics: ${active?.label}`}
                src={src}
                onLoad={() => setBusy(false)}
                style={{ display: 'block', width: '100%', height: 'calc(100vh - 250px)', minHeight: 560, border: 0, background: 'transparent' }}
              />
            )}
          </div>
        </>
      )}
    </Stack>
  )
}
