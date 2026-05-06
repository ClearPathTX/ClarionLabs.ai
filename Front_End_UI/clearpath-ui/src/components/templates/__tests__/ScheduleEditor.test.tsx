import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ScheduleEditor } from '../ScheduleEditor'
import type { TemplateSchedule } from '../../../services/templatesApi'

// Mock the templates API surface — only the methods this component touches.
const createScheduleMock = vi.fn()
const updateScheduleMock = vi.fn()
vi.mock('../../../services/templatesApi', () => ({
  default: {
    createSchedule: (...args: unknown[]) => createScheduleMock(...args),
    updateSchedule: (...args: unknown[]) => updateScheduleMock(...args),
  },
}))

// Mock the auth user so the TZ label is deterministic in tests.
const getUserMock = vi.fn()
vi.mock('../../../services/authApi', () => ({
  authApi: {
    getUser: () => getUserMock(),
  },
}))


function makeSchedule(partial: Partial<TemplateSchedule> = {}): TemplateSchedule {
  return {
    id: 1,
    template_id: 100,
    cadence: 'daily',
    at_local_time: '08:00:00',
    weekday: null,
    day_of_month: null,
    cron_expr: null,
    delivery_channels: ['app'],
    enabled: true,
    next_run_at: '2026-05-07T08:00:00Z',
    last_run_at: null,
    last_run_status: null,
    created_at: '2026-05-01T00:00:00Z',
    updated_at: '2026-05-01T00:00:00Z',
    ...partial,
  }
}

describe('ScheduleEditor', () => {
  beforeEach(() => {
    createScheduleMock.mockReset()
    updateScheduleMock.mockReset()
    getUserMock.mockReset()
    getUserMock.mockReturnValue({ timezone: 'America/Phoenix' })
  })

  it('renders the user TZ label next to the time picker', () => {
    render(
      <ScheduleEditor
        mode="create"
        templateId={42}
        onCancel={vi.fn()}
        onSaved={vi.fn()}
      />,
    )
    expect(screen.getByTestId('schedule-tz')).toHaveTextContent('(America/Phoenix)')
  })

  it('falls back to America/New_York when user has no TZ set', () => {
    getUserMock.mockReturnValue({})
    render(
      <ScheduleEditor
        mode="create"
        templateId={42}
        onCancel={vi.fn()}
        onSaved={vi.fn()}
      />,
    )
    expect(screen.getByTestId('schedule-tz')).toHaveTextContent('(America/New_York)')
  })

  it('App delivery channel is checked + disabled; Email is disabled with helper text', () => {
    render(
      <ScheduleEditor
        mode="create"
        templateId={42}
        onCancel={vi.fn()}
        onSaved={vi.fn()}
      />,
    )
    const app = screen.getByTestId('schedule-channel-app') as HTMLInputElement
    expect(app.checked).toBe(true)
    expect(app.disabled).toBe(true)
    const email = screen.getByTestId('schedule-channel-email') as HTMLInputElement
    expect(email.disabled).toBe(true)
    expect(screen.getByText(/Coming soon/i)).toBeInTheDocument()
  })

  it('shows weekly fields only when weekly cadence is selected', async () => {
    const user = userEvent.setup()
    render(
      <ScheduleEditor
        mode="create"
        templateId={42}
        onCancel={vi.fn()}
        onSaved={vi.fn()}
      />,
    )
    expect(screen.queryByTestId('schedule-weekday')).not.toBeInTheDocument()
    await user.click(screen.getByLabelText('Weekly'))
    expect(screen.getByTestId('schedule-weekday')).toBeInTheDocument()
    // Switching back hides the field.
    await user.click(screen.getByLabelText('Daily'))
    expect(screen.queryByTestId('schedule-weekday')).not.toBeInTheDocument()
  })

  it('shows monthly day-of-month field with the short-month helper text', async () => {
    const user = userEvent.setup()
    render(
      <ScheduleEditor
        mode="create"
        templateId={42}
        onCancel={vi.fn()}
        onSaved={vi.fn()}
      />,
    )
    await user.click(screen.getByLabelText('Monthly'))
    expect(screen.getByTestId('schedule-day-of-month')).toBeInTheDocument()
    expect(screen.getByText(/29-31 collapse to the last day of short months/i)).toBeInTheDocument()
  })

  it('shows cron field for custom cadence', async () => {
    const user = userEvent.setup()
    render(
      <ScheduleEditor
        mode="create"
        templateId={42}
        onCancel={vi.fn()}
        onSaved={vi.fn()}
      />,
    )
    await user.click(screen.getByLabelText('Custom'))
    expect(screen.getByTestId('schedule-cron')).toBeInTheDocument()
  })

  it('rejects invalid cron expression (not 5 fields)', async () => {
    const user = userEvent.setup()
    render(
      <ScheduleEditor
        mode="create"
        templateId={42}
        onCancel={vi.fn()}
        onSaved={vi.fn()}
      />,
    )
    await user.click(screen.getByLabelText('Custom'))
    const cron = screen.getByTestId('schedule-cron') as HTMLInputElement
    await user.clear(cron)
    await user.type(cron, 'bogus')
    await user.click(screen.getByTestId('schedule-save'))
    expect(screen.getByTestId('schedule-error')).toHaveTextContent(/5 fields/i)
    expect(createScheduleMock).not.toHaveBeenCalled()
  })

  it('rejects out-of-range day_of_month', async () => {
    const user = userEvent.setup()
    render(
      <ScheduleEditor
        mode="create"
        templateId={42}
        onCancel={vi.fn()}
        onSaved={vi.fn()}
      />,
    )
    await user.click(screen.getByLabelText('Monthly'))
    const dom = screen.getByTestId('schedule-day-of-month') as HTMLInputElement
    await user.clear(dom)
    await user.type(dom, '40')
    await user.click(screen.getByTestId('schedule-save'))
    expect(screen.getByTestId('schedule-error')).toHaveTextContent(/between 1 and 31/i)
  })

  it('submits create with HH:MM:SS time format and app channel', async () => {
    const user = userEvent.setup()
    createScheduleMock.mockResolvedValue(makeSchedule({ id: 7 }))
    const onSaved = vi.fn()
    render(
      <ScheduleEditor
        mode="create"
        templateId={42}
        onCancel={vi.fn()}
        onSaved={onSaved}
      />,
    )
    await user.click(screen.getByTestId('schedule-save'))
    await waitFor(() => expect(createScheduleMock).toHaveBeenCalledTimes(1))
    const [tplId, body] = createScheduleMock.mock.calls[0]
    expect(tplId).toBe(42)
    expect(body.cadence).toBe('daily')
    expect(body.at_local_time).toMatch(/^\d{2}:\d{2}:00$/) // appended :00
    expect(body.delivery_channels).toEqual(['app'])
    expect(onSaved).toHaveBeenCalledWith(expect.objectContaining({ id: 7 }))
  })

  it('edit mode pre-populates fields and patches via updateSchedule', async () => {
    const user = userEvent.setup()
    updateScheduleMock.mockResolvedValue(makeSchedule({ id: 5, cadence: 'weekly', weekday: 2 }))
    const onSaved = vi.fn()
    render(
      <ScheduleEditor
        mode="edit"
        templateId={42}
        initial={makeSchedule({
          id: 5,
          cadence: 'weekly',
          weekday: 2,
          at_local_time: '14:30:00',
        })}
        onCancel={vi.fn()}
        onSaved={onSaved}
      />,
    )
    // Weekly was pre-selected -> weekday picker is rendered.
    expect(screen.getByTestId('schedule-weekday')).toBeInTheDocument()
    // Time input was pre-filled to 14:30.
    expect((screen.getByTestId('schedule-time') as HTMLInputElement).value).toBe('14:30')
    await user.click(screen.getByTestId('schedule-save'))
    await waitFor(() => expect(updateScheduleMock).toHaveBeenCalledTimes(1))
    expect(updateScheduleMock.mock.calls[0][0]).toBe(5)
  })

  it('cancel fires the onCancel handler without calling the API', async () => {
    const user = userEvent.setup()
    const onCancel = vi.fn()
    render(
      <ScheduleEditor
        mode="create"
        templateId={42}
        onCancel={onCancel}
        onSaved={vi.fn()}
      />,
    )
    await user.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(onCancel).toHaveBeenCalledTimes(1)
    expect(createScheduleMock).not.toHaveBeenCalled()
  })

  it('surfaces API errors as a visible alert', async () => {
    const user = userEvent.setup()
    createScheduleMock.mockRejectedValue(new Error('boom'))
    render(
      <ScheduleEditor
        mode="create"
        templateId={42}
        onCancel={vi.fn()}
        onSaved={vi.fn()}
      />,
    )
    await user.click(screen.getByTestId('schedule-save'))
    await waitFor(() =>
      expect(screen.getByTestId('schedule-error')).toHaveTextContent('boom'),
    )
  })
})
