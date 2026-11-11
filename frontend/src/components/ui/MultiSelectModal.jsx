import { useEffect, useMemo, useState } from 'react'
import { Button, Checkbox, Group, Modal, ScrollArea, Table, Text, TextInput } from '@mantine/core'
import { Search } from 'lucide-react'

/**
 * "Select [Multiple] ..." window (legacy frmUtlMultiSelection): a checklist of accounts with a Sel column, OK and Cancel.
 *   items: [{ id, name, group? }]   value: array of selected ids (strings)   onApply(ids)   onClose()
 * OK with nothing ticked returns [] (the caller unticks its "Select Multiple" box, like the legacy form).
 */
export default function MultiSelectModal({ opened, onClose, onApply, title = 'Select [Multiple]', items = [], value = [], groupLabel = 'Group', nameLabel = 'Name' }) {
  const [sel, setSel] = useState(() => new Set(value.map(String)))
  const [q, setQ] = useState('')

  useEffect(() => {
    if (opened) {
      setSel(new Set(value.map(String)))
      setQ('')
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [opened])

  const shown = useMemo(() => {
    const s = q.trim().toLowerCase()
    return s ? items.filter((i) => `${i.name} ${i.group || ''}`.toLowerCase().includes(s)) : items
  }, [items, q])
  const hasGroup = items.some((i) => i.group)
  const allShown = shown.length > 0 && shown.every((i) => sel.has(String(i.id)))
  const someShown = shown.some((i) => sel.has(String(i.id)))

  const toggle = (id, on) =>
    setSel((cur) => {
      const next = new Set(cur)
      if (on) next.add(String(id))
      else next.delete(String(id))
      return next
    })
  const toggleAll = (on) =>
    setSel((cur) => {
      const next = new Set(cur)
      shown.forEach((i) => (on ? next.add(String(i.id)) : next.delete(String(i.id))))
      return next
    })

  return (
    <Modal opened={opened} onClose={onClose} title={title} size="lg" centered closeOnClickOutside={false}>
      <TextInput aria-label="Search" placeholder="Search" leftSection={<Search size={14} />} value={q} onChange={(e) => setQ(e.currentTarget.value)} mb="sm" data-autofocus />
      <ScrollArea.Autosize mah={380} type="auto">
        <Table stickyHeader withRowBorders highlightOnHover>
          <Table.Thead>
            <Table.Tr>
              <Table.Th w={56}>
                <Checkbox aria-label="Select all" color="kumkum" checked={allShown} indeterminate={someShown && !allShown} onChange={(e) => toggleAll(e.currentTarget.checked)} />
              </Table.Th>
              <Table.Th>{nameLabel}</Table.Th>
              {hasGroup && <Table.Th>{groupLabel}</Table.Th>}
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {shown.length === 0 && (
              <Table.Tr><Table.Td colSpan={hasGroup ? 3 : 2}><Text c="dimmed" ta="center" p="sm">Nothing to select.</Text></Table.Td></Table.Tr>
            )}
            {shown.map((i) => (
              <Table.Tr key={i.id} onClick={() => toggle(i.id, !sel.has(String(i.id)))} style={{ cursor: 'pointer' }}>
                <Table.Td><Checkbox aria-label={`Select ${i.name}`} color="kumkum" checked={sel.has(String(i.id))} onChange={(e) => toggle(i.id, e.currentTarget.checked)} onClick={(e) => e.stopPropagation()} /></Table.Td>
                <Table.Td>{i.name}</Table.Td>
                {hasGroup && <Table.Td>{i.group}</Table.Td>}
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </ScrollArea.Autosize>
      <Group justify="space-between" mt="md">
        <Text size="sm" c="dimmed">{sel.size} selected of {items.length}</Text>
        <Group gap="sm">
          <Button variant="default" onClick={onClose}>Cancel</Button>
          <Button color="kumkum" onClick={() => onApply(items.map((i) => String(i.id)).filter((id) => sel.has(id)))}>OK</Button>
        </Group>
      </Group>
    </Modal>
  )
}
