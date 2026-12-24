import { useEffect, useState } from 'react'
import { ActionIcon, Button, Group, Modal, Stack, Text, TextInput, Tooltip } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Eye, Pencil, Plus, Printer, Star, Trash2, Zap } from 'lucide-react'
import DocFieldsForm, { docFieldErrors } from '../../components/DocFieldsForm'
import { DateInput } from '../../components/ui/AppDates'
import useDocFields from '../../hooks/useDocFields'
import useRowPrint from '../../hooks/useRowPrint'
import useRights from '../../hooks/useRights'
import { useConfirm } from '../../components/ui/ConfirmProvider'
import EmptyState from '../../components/ui/EmptyState'
import * as sevaApi from '../../api/endpoints/seva'
import * as mastersApi from '../../api/endpoints/masters'
import { formatINR } from '../../utils/format'

const DOC_ID = 1263
const SEVA_MASTER_DOC_ID = 1265
// Left blank on a Direct Print bill: the devotee's identity is never collected for a walk-in quick entry.
const IDENTITY_CODES = ['KNAME', 'GOTHRAID', 'NAKSHATRAID', 'RASHIID', 'SECKNAME', 'SECNAKSHATRAID', 'SECRASHIID']
// Kept out of the template form too: nothing a walk-in preset needs to ask - Payment keeps its Designer default (Cash).
const EXTRA_HIDDEN_CODES = ['MOBNUM', 'RMKS', 'PAYMENT', 'REFNO', 'GRPSEVAID']
const SKIP_CODES = [...IDENTITY_CODES, ...EXTRA_HIDDEN_CODES]

/**
 * Seva Entry > Direct Print: a short list of saved presets ("templates") for a walk-in devotee who gives no
 * name — pick the Sannidhi and Seva once, name it, and every time after that one click on its Printer icon
 * creates today's bill and sends it straight to print, no form. "+ New template" opens the same Designer form
 * Seva Entry itself uses (minus the devotee-identity fields) to add another preset.
 */
export default function DirectPrintDialog({ opened, onClose }) {
  const qc = useQueryClient()
  const confirm = useConfirm()
  const rights = useRights()
  const [view, setView] = useState('list') // 'list' | 'new'
  const [editingId, setEditingId] = useState(null) // template id being edited, null = creating a new one
  const [firing, setFiring] = useState(null) // { id, action: 'print' | 'preview' } - which row/button is in flight
  const rp = useRowPrint(DOC_ID, 'Seva Receipt')

  const { data: templates = [], isLoading } = useQuery({
    queryKey: ['direct-print-templates'],
    queryFn: sevaApi.listDirectPrintTemplates,
    enabled: opened,
  })

  // "+ New template" form state (reused Designer form, minus devotee-identity fields)
  const { fields } = useDocFields(DOC_ID)
  const [values, setValues] = useState({})
  const [resetKey, setResetKey] = useState(0)
  const [templateName, setTemplateName] = useState('')
  const [docDate, setDocDate] = useState(new Date()) // "Seva Date" shown on the form, always defaults to today
  const [rate, setRate] = useState(0) // the Seva master's amount
  const [rateText, setRateText] = useState('') // typed only when the master's rate is 0 (open-rate seva)
  const [attempted, setAttempted] = useState(false)
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    if (opened) setView('list')
  }, [opened])

  useEffect(() => {
    if (!values.SVAID) {
      setRate(0)
      return
    }
    let live = true
    mastersApi
      .getMasterRow(SEVA_MASTER_DOC_ID, values.SVAID)
      .then((row) => live && setRate(Number(row?.AMT) || 0))
      .catch(() => live && setRate(0))
    return () => {
      live = false
    }
  }, [values.SVAID])

  const effRate = rate > 0 ? rate : Number(rateText) || 0
  const errors = docFieldErrors(fields, values, SKIP_CODES)
  const firstError = (!templateName.trim() && 'Give the template a name') || Object.values(errors)[0] || (!effRate ? 'Enter the Rate (this seva has no fixed price)' : null)
  const shownErrors = attempted ? errors : {}

  function openNew() {
    setEditingId(null)
    setTemplateName('')
    setDocDate(new Date())
    setAttempted(false)
    setView('new')
  }

  // Edit icon: prefill the form from the saved template (its fields came back with the list, no extra fetch).
  // The Seva Date always shows today here too - it is this form's own date, never the bill's: every bill this
  // template prints (new or edited) is dated the day it is actually fired, not the day the template was set up.
  function openEdit(tpl) {
    setEditingId(tpl.id)
    setTemplateName(tpl.name)
    setValues(tpl.fields || {})
    setRateText(tpl.rate != null ? String(tpl.rate) : '')
    setDocDate(new Date())
    setAttempted(false)
    setView('new')
  }

  // Clears the form's own template-carry-over, for a genuinely different kind of preset.
  function clearForm() {
    setValues({})
    setRateText('')
    setAttempted(false)
    setResetKey((k) => k + 1)
  }

  async function saveTemplate() {
    setAttempted(true)
    if (firstError) {
      notifications.show({ title: 'Cannot save yet', message: firstError, color: 'red' })
      return
    }
    setSaving(true)
    try {
      const fieldsPayload = Object.fromEntries(
        Object.entries(values).filter(([k, v]) => !SKIP_CODES.includes(k) && v !== '' && v !== null && v !== undefined)
      )
      const body = { name: templateName.trim(), fields: fieldsPayload, rate: effRate }
      if (editingId) await sevaApi.updateDirectPrintTemplate(editingId, body)
      else await sevaApi.createDirectPrintTemplate(body)
      notifications.show({ message: `Template "${templateName.trim()}" saved`, color: 'teal' })
      qc.invalidateQueries({ queryKey: ['direct-print-templates'] })
      setEditingId(null)
      setView('list')
    } catch (err) {
      notifications.show({ title: 'Save failed', message: err?.response?.data?.detail || 'Save failed', color: 'red' })
    } finally {
      setSaving(false)
    }
  }

  // One click: create today's bill from this template and send it straight to the printer (the Printer icon's
  // own "direct print, dialog only if that fails" behaviour) - no form, ready for the next click right away.
  async function fastPrint(tpl) {
    setFiring({ id: tpl.id, action: 'print' })
    try {
      const res = await sevaApi.useDirectPrintTemplate(tpl.id)
      rp.print(res.seva_id)
      qc.invalidateQueries({ queryKey: ['sevas'] })
      qc.invalidateQueries({ queryKey: ['seva-next-no'] })
    } catch (err) {
      notifications.show({ title: 'Could not print', message: err?.response?.data?.detail || 'Save failed', color: 'red' })
    } finally {
      setFiring(null)
    }
  }

  // One click: create today's bill from this template and open its preview (so the receipt can be checked before
  // printing) rather than sending it straight to the printer.
  async function previewTemplate(tpl) {
    setFiring({ id: tpl.id, action: 'preview' })
    try {
      const res = await sevaApi.useDirectPrintTemplate(tpl.id)
      rp.preview(res.seva_id)
      qc.invalidateQueries({ queryKey: ['sevas'] })
      qc.invalidateQueries({ queryKey: ['seva-next-no'] })
    } catch (err) {
      notifications.show({ title: 'Could not create the bill', message: err?.response?.data?.detail || 'Save failed', color: 'red' })
    } finally {
      setFiring(null)
    }
  }

  // The default template is what the Seva Entry header pill shows by name and fires with no modal at all.
  async function toggleDefault(tpl) {
    try {
      if (tpl.is_default) await sevaApi.clearDefaultDirectPrintTemplate(tpl.id)
      else await sevaApi.setDefaultDirectPrintTemplate(tpl.id)
      qc.invalidateQueries({ queryKey: ['direct-print-templates'] })
    } catch (err) {
      notifications.show({ title: 'Could not set default', message: err?.response?.data?.detail || 'Save failed', color: 'red' })
    }
  }

  async function removeTemplate(tpl) {
    if (!(await confirm({ title: 'Remove this template?', message: `"${tpl.name}" will no longer be offered.`, confirmLabel: 'Remove' }))) return
    try {
      await sevaApi.deleteDirectPrintTemplate(tpl.id)
      qc.invalidateQueries({ queryKey: ['direct-print-templates'] })
    } catch (err) {
      notifications.show({ title: 'Could not remove', message: err?.response?.data?.detail || 'Remove failed', color: 'red' })
    }
  }

  return (
    <Modal opened={opened} onClose={onClose} size="lg" radius="lg" title={<Text fw={700} size="lg" style={{ fontFamily: 'Marcellus, Georgia, serif' }}>Direct Print</Text>}>
      {view === 'list' ? (
        <Stack gap="md">
          <Text size="sm" c="dimmed">
            Fast printing for a walk-in devotee: click a template's Printer icon and today's bill is created and sent
            to print at once — no form, no Name/Gothra/Nakshatra/Rashi on the receipt.
          </Text>
          {isLoading ? (
            <Text size="sm" c="dimmed">Loading…</Text>
          ) : templates.length === 0 ? (
            <EmptyState icon={Zap} title="No templates yet" hint="Add one below — pick the Sannidhi and Seva once, name it, and reuse it with a single click." />
          ) : (
            <Stack gap={6}>
              {templates.map((t) => (
                <Group key={t.id} justify="space-between" wrap="nowrap" gap="xs" p="sm" className="vt-recent-row" style={{ borderRadius: 10, border: '1px solid var(--vt-line)' }}>
                  <div style={{ minWidth: 0 }}>
                    <Group gap={6} wrap="nowrap">
                      <Text size="sm" fw={700} truncate>{t.name}</Text>
                      {t.is_default && <Text size="xs" fw={700} c="kumkum">· Default</Text>}
                    </Group>
                    <Text size="xs" c="dimmed" truncate>
                      {[t.sannidhi_text, t.seva_text].filter(Boolean).join(' · ')}{t.rate != null ? ` · ${formatINR(t.rate)}` : ''}
                    </Text>
                  </div>
                  <Group gap={4} wrap="nowrap">
                    <Tooltip label={t.is_default ? 'Remove as default' : 'Set as default (shown on Seva Entry)'} withArrow>
                      <ActionIcon variant="subtle" color={t.is_default ? 'gold' : 'gray'} size={36} aria-label={t.is_default ? `Remove ${t.name} as default` : `Set ${t.name} as default`} onClick={() => toggleDefault(t)}>
                        <Star size={16} fill={t.is_default ? 'currentColor' : 'none'} />
                      </ActionIcon>
                    </Tooltip>
                    <Tooltip label="Preview" withArrow>
                      <ActionIcon variant="subtle" color="kumkum" size={36} aria-label={`Preview ${t.name}`} loading={firing?.id === t.id && firing.action === 'preview'} onClick={() => previewTemplate(t)}>
                        <Eye size={16} />
                      </ActionIcon>
                    </Tooltip>
                    <Tooltip label="Edit" withArrow>
                      <ActionIcon variant="subtle" color="kumkum" size={36} aria-label={`Edit ${t.name}`} onClick={() => openEdit(t)}>
                        <Pencil size={16} />
                      </ActionIcon>
                    </Tooltip>
                    <Tooltip label="Remove" withArrow>
                      <ActionIcon variant="subtle" color="red" size={36} aria-label={`Remove ${t.name}`} onClick={() => removeTemplate(t)}>
                        <Trash2 size={16} />
                      </ActionIcon>
                    </Tooltip>
                    <Tooltip label="Print now" withArrow>
                      <ActionIcon variant="light" color="kumkum" size={36} aria-label={`Print ${t.name}`} loading={firing?.id === t.id && firing.action === 'print'} onClick={() => fastPrint(t)}>
                        <Printer size={18} />
                      </ActionIcon>
                    </Tooltip>
                  </Group>
                </Group>
              ))}
            </Stack>
          )}
          <Group justify="space-between">
            {rights.add ? (
              <Button variant="light" color="kumkum" leftSection={<Plus size={16} />} onClick={openNew}>New template</Button>
            ) : <span />}
            <Button variant="default" onClick={onClose}>Close</Button>
          </Group>
        </Stack>
      ) : (
        <Stack gap="md">
          <Text fw={700} style={{ fontFamily: 'Marcellus, Georgia, serif' }}>{editingId ? 'Edit template' : 'New template'}</Text>
          <Text size="sm" c="dimmed">
            Pick the Sannidhi and Seva and name this preset — the Name, Gothra, Nakshatra and Rashi stay blank on
            every bill it prints. The form keeps what you last entered as a starting point; use Clear to start blank.
            The Seva Date always shows today — every bill this template prints is dated the day it actually fires.
          </Text>
          <Group grow align="flex-end">
            <TextInput
              className="vt-field-required"
              label="Template name"
              placeholder="e.g. General Darshan Offering"
              required
              value={templateName}
              onChange={(e) => setTemplateName(e.currentTarget.value)}
              error={attempted && !templateName.trim() ? 'Required' : undefined}
            />
            <DateInput label="Seva Date" value={docDate} onChange={(v) => v && setDocDate(v)} />
          </Group>
          <DocFieldsForm docId={DOC_ID} values={values} setValue={(c, v) => setValues((cur) => ({ ...cur, [c]: v }))} setValues={setValues} resetKey={resetKey} errors={shownErrors} skip={SKIP_CODES} />
          {values.SVAID ? (
            <Group gap="sm" align="flex-end" wrap="wrap">
              <TextInput
                label="Rate"
                w={140}
                readOnly={rate > 0}
                value={rate > 0 ? String(rate) : rateText}
                onChange={(e) => setRateText(e.currentTarget.value.replace(/[^0-9.]/g, ''))}
                description={rate > 0 ? 'Seva price' : 'Open rate: enter'}
                styles={{ input: { fontWeight: 600 } }}
              />
              <TextInput label="Amount" w={140} readOnly value={effRate ? formatINR(effRate) : ''} description="Per bill" styles={{ input: { fontWeight: 600 } }} />
            </Group>
          ) : null}
          <Group justify="space-between">
            <Button variant="subtle" color="gray" onClick={clearForm}>Clear</Button>
            <Group gap="sm">
              <Button variant="default" onClick={() => { setEditingId(null); setView('list') }}>Cancel</Button>
              <Button color="kumkum" loading={saving} onClick={saveTemplate}>Save template</Button>
            </Group>
          </Group>
        </Stack>
      )}
      {rp.dialog}
    </Modal>
  )
}
