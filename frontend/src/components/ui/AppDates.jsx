import { forwardRef } from 'react'
import dayjs from 'dayjs'
import { DateInput as MantineDateInput, DatePickerInput as MantineDatePickerInput } from '@mantine/dates'
import { DATE_FORMAT, parseTypedDate } from '../../utils/dateRange'

/**
 * The app's date fields. Every screen imports these instead of @mantine/dates, so every date is shown as 26-Oct-2026,
 * has the calendar to pick from, and (DateInput) can also be typed as 26-Oct-2026, 26/10/2026 or 26-10-2026.
 * Every calendar marks today's cell (theme/global.css) and shows "Today: Monday, 09/11/2026" under the month grid; clicking that footer sets the field to today.
 */

// The footer text lives in a CSS variable (a pseudo-element under the calendar prints it); it is renewed at midnight, so a tab left
// open overnight still shows the right day.
function publishToday() {
  if (typeof document === 'undefined') return
  document.documentElement.style.setProperty('--vt-today-text', `"Today: ${dayjs().format('dddd, DD/MM/YYYY')}"`)
}
if (typeof window !== 'undefined' && !window.__vtTodayTimer) {
  const tick = () => {
    publishToday()
    window.__vtTodayTimer = setTimeout(tick, dayjs().add(1, 'day').startOf('day').diff(dayjs()) + 1000)
  }
  tick()
  document.addEventListener('visibilitychange', () => document.visibilityState === 'visible' && publishToday())
}

// Clicking the "Today: ..." footer of an open calendar puts today's date in that field (the From date of a range). The footer is a CSS
// pseudo-element of the dropdown, so one capturing listener finds the click by its position in the dropdown's bottom strip.
let activePicker = null // { props } of the date field that was last focused / clicked
if (typeof document !== 'undefined' && !window.__vtTodayClick) {
  window.__vtTodayClick = true
  document.addEventListener(
    'click',
    (e) => {
      const dd = e.target instanceof Element ? e.target.closest('.mantine-Popover-dropdown') : null
      if (!dd || e.target !== dd || !dd.querySelector('[class*="-month"]') || !activePicker) return
      if (e.clientY < dd.getBoundingClientRect().bottom - 38) return // only the footer strip, not the padding around the month grid
      const { onChange, type, minDate, maxDate, disabled, readOnly } = activePicker.props
      const today = dayjs().startOf('day').toDate()
      if (!onChange || disabled || readOnly) return
      if ((minDate && dayjs(today).isBefore(minDate, 'day')) || (maxDate && dayjs(today).isAfter(maxDate, 'day'))) return
      onChange(type === 'range' ? [today, null] : today)
      setTimeout(() => {
        const a = document.activeElement
        a?.dispatchEvent?.(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
        a?.blur?.()
      }, 0)
    },
    true
  )
}
const track = (props) => ({
  onFocus: (e) => { activePicker = { props }; props.onFocus?.(e) },
  onClick: (e) => { activePicker = { props }; props.onClick?.(e) },
})

export const DateInput = forwardRef(function DateInput(props, ref) {
  return <MantineDateInput ref={ref} valueFormat={DATE_FORMAT} placeholder={DATE_FORMAT} dateParser={parseTypedDate} highlightToday {...props} {...track(props)} />
})

export const DatePickerInput = forwardRef(function DatePickerInput(props, ref) {
  return <MantineDatePickerInput ref={ref} valueFormat={DATE_FORMAT} placeholder={DATE_FORMAT} highlightToday {...props} {...track(props)} />
})
