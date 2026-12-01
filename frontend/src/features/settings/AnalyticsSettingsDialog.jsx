import { useEffect, useState } from 'react'
import { Alert, Group, Loader, Modal, Text, Title, useComputedColorScheme } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { BarChart3, TriangleAlert } from 'lucide-react'
import * as api from '../../api/endpoints/analytics'

const errText = (e) => e?.response?.data?.detail || e?.message || 'Something went wrong'

/**
 * Global Settings > Other Settings... > Analytical Dashboard Settings (ADMIN). The Google Sheet link, encryption,
 * cache time, header colour, the daily automatic transfer and the access log are the analytics service's own Settings
 * page, shown here in a frame (one-time sign-in link with embed=1, so it carries no second header).
 */
export default function AnalyticsSettingsDialog({ onClose }) {
  const scheme = useComputedColorScheme('light')
  const { data, isLoading } = useQuery({ queryKey: ['analytics-status'], queryFn: api.analyticsStatus, staleTime: 0 })
  const [src, setSrc] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const ready = data?.configured && data?.reachable

  useEffect(() => {
    if (!ready) return
    let live = true
    api.analyticsLink('/settings', scheme, true)
      .then(({ url }) => live && setSrc(url))
      .catch((e) => { if (live) { setError(errText(e)); setLoading(false) } })
    return () => { live = false }
  }, [ready, scheme])

  return (
    <Modal opened onClose={onClose} size="xl" radius="lg" title={<Group gap="xs"><BarChart3 size={18} aria-hidden /><Title order={4}>Analytical Dashboard Settings</Title></Group>}>
      {error && <Alert color="red" icon={<TriangleAlert size={16} />} mb="sm">{error}</Alert>}
      {!isLoading && !ready && (
        <Alert color="yellow" icon={<TriangleAlert size={16} />} title="Seva Analytics is not available yet">
          {!data?.configured
            ? 'Set MD_LINK_SECRET in backend/.env (the same text as backend/analytics_service/secrets/link-secret) and restart the backend.'
            : 'Start the analytics service (backend/analytics_service, port 8765), or ask an administrator to.'}
        </Alert>
      )}
      {ready && (
        <>
          <Text size="xs" c="dimmed" mb={6}>Where the data goes, the daily automatic transfer, and who did what.</Text>
          {loading && <Loader size="sm" color="kumkum" />}
          {src && (
            <iframe
              title="Analytical Dashboard Settings"
              src={src}
              onLoad={() => setLoading(false)}
              style={{ display: 'block', width: '100%', height: '68vh', minHeight: 480, border: '1px solid var(--vt-line)', borderRadius: 12, background: 'var(--vt-sandal)' }}
            />
          )}
        </>
      )}
    </Modal>
  )
}
