import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ScheduleList } from '../ScheduleList'
import type { TemplateSchedule } from '../../../services/templatesApi'

const listSchedulesMock = vi.fn()
const deleteScheduleMock = vi.fn()
const createScheduleMock = vi.fn()
const updateScheduleMock = vi.fn()

vi.mock('../../../services/templatesApi', () => ({
  default: {
    listSchedules: (...args: unknown[]) => listSchedulesMock(...args),
    deleteSchedule: (...args: unknown[]) => deleteScheduleMock(...args),
    createSchedule: (...args: unknown[]) => createScheduleMock(...args),
    updateSchedule: (...args: unknown[]) => updateScheduleMock(...args),
  },
}))

vi.mock('../../../services/authApi', () => ({
  authApi: {
    getUser: () => ({ timezone: 'America/Phoenix' }),
  },
}))


function makeSchedule(partial: Partial<TemplateSchedule> = {}): TemplateSchedule {
  return {
    id: 1,
    template_id: 42,
    cadence: 'daily',
    at_local_time: '08:00:00',
    weekday: null,
    day_of_month: null,
    cron_expr: null,
    delivery_channels: ['app'],
    enabled: true,
    next_run_at: '2026-05-07T15:00:00Z', // 8:00 AM Phoenix (UTC-7)
    last_run_at: null,
    last_run_status: null,
    created_at: '2026-05-01T00:00:00Z',
    updated_at: '2026-05-01T00:00:00Z',
    ...partial,
  }
}

describe('ScheduleList', () => {
  beforeEach(() => {
    listSchedulesMock.mockReset()
    deleteScheduleMock.mockReset()
    createScheduleMock.mockReset()
    updateScheduleMock.mockReset()
  })

  it('renders empty state when no schedules exist', async () => {
    listSchedulesMock.mockResolvedValue([])
    render(<ScheduleList templateId={42} />)
    await waitFor(() =>
      expect(screen.getByTestId('schedule-list-empty')).toBeInTheDocument(),
    )
    expect(screen.getByTestId('schedule-list-empty')).toHaveTextContent(/No schedules yet/i)
  })

  it('lists schedules with cadence + next-fire time + TZ in the row', async () => {
    listSchedulesMock.mockResolvedValue([
      makeSchedule({ id: 1, cadence: 'daily' }),
      makeSchedule({
        id: 2,
        cadence: 'weekly',
        weekday: 0, // Monday
      }),
      makeSchedule({
        id: 3,
        cadence: 'monthly',
        day_of_month: 15,
      }),
      makeSchedule({
        id: 4,
        cadence: 'custom',
        cron_expr: '0 9 * * 1-5',
      }),
    ])
    render(<ScheduleList templateId={42} />)
    await waitFor(() =>
      expect(screen.getByTestId('schedule-row-1')).toBeInTheDocument(),
    )
    expect(screen.getByText('Daily')).toBeInTheDocument()
    expect(screen.getByText('Weekly · Mon')).toBeInTheDocument()
    expect(screen.getByText('Monthly · day 15')).toBeInTheDocument()
    expect(screen.getByText(/Custom · 0 9/)).toBeInTheDocument()
    // The TZ label rides on every next-fire string.
    const nexts = screen.getAllByText(/America\/Phoenix/)
    expect(nexts.length).toBe(4)
  })

  it('renders a "Paused" pill on disabled schedules', async () => {
    listSchedulesMock.mockResolvedValue([
      makeSchedule({ id: 9, enabled: false }),
    ])
    render(<ScheduleList templateId={42} />)
    await waitFor(() => expect(screen.getByText('Paused')).toBeInTheDocument())
  })

  it('renders the last_run_status pill when set', async () => {
    listSchedulesMock.mockResolvedValue([
      makeSchedule({ id: 1, last_run_status: 'succeeded' }),
      makeSchedule({ id: 2, last_run_status: 'failed' }),
    ])
    render(<ScheduleList templateId={42} />)
    await waitFor(() => {
      expect(screen.getByText('Succeeded')).toBeInTheDocument()
      expect(screen.getByText('Failed')).toBeInTheDocument()
    })
  })

  it('"+ New schedule" toggles the inline editor', async () => {
    const user = userEvent.setup()
    listSchedulesMock.mockResolvedValue([])
    render(<ScheduleList templateId={42} />)
    await waitFor(() => expect(screen.getByTestId('schedule-new')).toBeInTheDocument())
    expect(screen.queryByTestId('schedule-editor')).not.toBeInTheDocument()
    await user.click(screen.getByTestId('schedule-new'))
    expect(screen.getByTestId('schedule-editor')).toBeInTheDocument()
  })

  it('after a successful create the new schedule appears in the list', async () => {
    const user = userEvent.setup()
    listSchedulesMock.mockResolvedValue([])
    createScheduleMock.mockResolvedValue(makeSchedule({ id: 99, cadence: 'daily' }))
    render(<ScheduleList templateId={42} />)
    await waitFor(() => expect(screen.getByTestId('schedule-new')).toBeInTheDocument())
    await user.click(screen.getByTestId('schedule-new'))
    await user.click(screen.getByTestId('schedule-save'))
    await waitFor(() =>
      expect(screen.getByTestId('schedule-row-99')).toBeInTheDocument(),
    )
  })

  it('edit on a row swaps to the inline editor for that row', async () => {
    const user = userEvent.setup()
    listSchedulesMock.mockResolvedValue([makeSchedule({ id: 5 })])
    render(<ScheduleList templateId={42} />)
    await waitFor(() =>
      expect(screen.getByTestId('schedule-row-5')).toBeInTheDocument(),
    )
    await user.click(screen.getByTestId('schedule-edit-5'))
    expect(screen.getByTestId('schedule-editor')).toBeInTheDocument()
  })

  it('delete prompts via window.confirm and removes the row on accept', async () => {
    const user = userEvent.setup()
    listSchedulesMock.mockResolvedValue([makeSchedule({ id: 5 })])
    deleteScheduleMock.mockResolvedValue(undefined)
    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(true)
    render(<ScheduleList templateId={42} />)
    await waitFor(() =>
      expect(screen.getByTestId('schedule-row-5')).toBeInTheDocument(),
    )
    await user.click(screen.getByTestId('schedule-delete-5'))
    expect(confirmSpy).toHaveBeenCalled()
    expect(deleteScheduleMock).toHaveBeenCalledWith(5)
    await waitFor(() =>
      expect(screen.queryByTestId('schedule-row-5')).not.toBeInTheDocument(),
    )
    confirmSpy.mockRestore()
  })

  it('delete is a no-op when the user dismisses the confirm', async () => {
    const user = userEvent.setup()
    listSchedulesMock.mockResolvedValue([makeSchedule({ id: 5 })])
    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(false)
    render(<ScheduleList templateId={42} />)
    await waitFor(() =>
      expect(screen.getByTestId('schedule-row-5')).toBeInTheDocument(),
    )
    await user.click(screen.getByTestId('schedule-delete-5'))
    expect(deleteScheduleMock).not.toHaveBeenCalled()
    expect(screen.getByTestId('schedule-row-5')).toBeInTheDocument()
    confirmSpy.mockRestore()
  })
})
