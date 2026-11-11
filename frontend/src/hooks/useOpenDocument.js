import { useCallback } from 'react'
import { useNavigate } from 'react-router-dom'
import { notifications } from '@mantine/notifications'
import * as reportsApi from '../api/endpoints/reports'
import { CAPTION_ROUTE } from '../components/AppShellLayout'

/**
 * Double-click on a report line opens the document behind it (legacy vsfView_DoubleClick: DocShForm -> UtlTransactions ->
 * the voucher or transaction form, loaded with that record). Vouchers open the record itself (`?open=<id>`); other
 * documents open their screen and the number to look for is shown.
 */
export default function useOpenDocument() {
  const navigate = useNavigate()
  return useCallback(
    async ({ docType, trnId = 0, trnNo = '' }) => {
      if (!docType) return notifications.show({ message: 'Invalid Doc Name....', color: 'red' })
      if (!trnId && !trnNo) return notifications.show({ message: 'Invalid Transaction ID....', color: 'red' })
      try {
        const d = await reportsApi.docLink({ doc_type: docType, trn_id: trnId || 0, trn_no: trnNo || '' })
        const route = CAPTION_ROUTE[d.doc_name]
        if (!route) return notifications.show({ message: `${d.doc_name} cannot be opened from here`, color: 'yellow' })
        if (d.is_voucher) navigate(`${route}?open=${d.record_id}`)
        else {
          navigate(route)
          notifications.show({ message: `Opened ${d.doc_name}${trnNo ? ` - find ${trnNo}` : ''}`, color: 'blue' })
        }
      } catch (e) {
        notifications.show({ message: e?.response?.data?.detail || 'Could not open the document', color: 'red' })
      }
    },
    [navigate]
  )
}
