import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  ChevronLeft,
  ChevronRight,
  CheckCircle2,
  AlertTriangle,
  Phone,
  Calendar as CalendarIcon,
  ListChecks,
} from 'lucide-react'
import { CRMLayout, getCrmBase } from '../components/crm'
import { crmApi } from '../services/crmApi'
import type { CRMTask, LeadListItem } from '../services/crmApi'

// Build a simple month calendar grid
const buildCalendar = (year: number, month: number) => {
  const first = new Date(year, month, 1)
  const startDay = first.getDay() // 0=Sun
  const daysInMonth = new Date(year, month + 1, 0).getDate()
  const weeks: (number | null)[][] = []
  let week: (number | null)[] = Array(startDay).fill(null)

  for (let d = 1; d <= daysInMonth; d++) {
    week.push(d)
    if (week.length === 7) {
      weeks.push(week)
      week = []
    }
  }
  if (week.length > 0) {
    while (week.length < 7) week.push(null)
    weeks.push(week)
  }
  return weeks
}

const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
const DAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']

const dateKey = (d: Date) => d.toISOString().slice(0, 10)

export const CRMCalendar = () => {
  const navigate = useNavigate()
  const crmBase = getCrmBase()

  const today = new Date()
  const [year, setYear] = useState(today.getFullYear())
  const [month, setMonth] = useState(today.getMonth())
  const [tasks, setTasks] = useState<CRMTask[]>([])
  const [followUpLeads, setFollowUpLeads] = useState<LeadListItem[]>([])
  const [loading, setLoading] = useState(true)
  const [selectedDate, setSelectedDate] = useState<string>(dateKey(today))

  useEffect(() => {
    let cancelled = false
    ;(async () => {
      setLoading(true)
      try {
        const [taskRes, leadsRes] = await Promise.all([
          crmApi.getMyTasks({ pageSize: 200, includeDone: true }).catch(() => ({ tasks: [] as CRMTask[] })),
          crmApi.getMyLeads({ page_size: 200 }).catch(() => ({ leads: [] as LeadListItem[] })),
        ])
        if (!cancelled) {
          setTasks((taskRes as any).tasks || [])
          setFollowUpLeads(((leadsRes as any).leads || []).filter((l: LeadListItem) => l.next_follow_up_at))
        }
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => { cancelled = true }
  }, [])

  const weeks = useMemo(() => buildCalendar(year, month), [year, month])

  // Map dates to items
  const tasksByDate = useMemo(() => {
    const map: Record<string, CRMTask[]> = {}
    for (const t of tasks) {
      if (!t.due_date) continue
      const key = t.due_date.slice(0, 10)
      if (!map[key]) map[key] = []
      map[key].push(t)
    }
    return map
  }, [tasks])

  const followUpsByDate = useMemo(() => {
    const map: Record<string, LeadListItem[]> = {}
    for (const l of followUpLeads) {
      if (!l.next_follow_up_at) continue
      const key = l.next_follow_up_at.slice(0, 10)
      if (!map[key]) map[key] = []
      map[key].push(l)
    }
    return map
  }, [followUpLeads])

  const prevMonth = () => {
    if (month === 0) { setYear(year - 1); setMonth(11) }
    else setMonth(month - 1)
  }
  const nextMonth = () => {
    if (month === 11) { setYear(year + 1); setMonth(0) }
    else setMonth(month + 1)
  }
  const goToday = () => {
    setYear(today.getFullYear())
    setMonth(today.getMonth())
    setSelectedDate(dateKey(today))
  }

  const todayStr = dateKey(today)
  const selectedTasks = tasksByDate[selectedDate] || []
  const selectedFollowUps = followUpsByDate[selectedDate] || []

  return (
    <CRMLayout title="Calendar" subtitle="Tasks and follow-ups">
      <div className="p-6 grid grid-cols-1 lg:grid-cols-[1fr_360px] gap-6">
        {/* Calendar grid */}
        <div className="rounded-lg border border-(--hairline) bg-(--surface-2) overflow-hidden">
          {/* Month nav */}
          <div className="px-5 py-3 border-b border-(--hairline) flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              <CalendarIcon className="w-4 h-4 text-(--accent)" />
              <h2 className="text-sm font-bold text-(--ink)">{MONTHS[month]} {year}</h2>
            </div>
            <div className="flex items-center gap-1.5">
              <button onClick={goToday} className="px-3 py-1 rounded-full bg-(--accent-soft) border border-(--accent-line) text-(--accent) hover:bg-(--accent-soft) text-[10px] font-medium">Today</button>
              <button onClick={prevMonth} className="p-1.5 rounded-md hover:bg-(--surface-3) text-(--ink-soft) hover:text-(--ink)"><ChevronLeft className="w-3.5 h-3.5" /></button>
              <button onClick={nextMonth} className="p-1.5 rounded-md hover:bg-(--surface-3) text-(--ink-soft) hover:text-(--ink)"><ChevronRight className="w-3.5 h-3.5" /></button>
            </div>
          </div>

          {loading ? (
            <div className="p-12 text-center text-(--accent) animate-pulse">Loading calendar...</div>
          ) : (
            <div className="p-4">
              {/* Day headers */}
              <div className="grid grid-cols-7 gap-1 mb-2">
                {DAYS.map((d) => (
                  <div key={d} className="text-center text-[10px] uppercase tracking-wider text-(--ink-mute) py-1">{d}</div>
                ))}
              </div>
              {/* Weeks */}
              {weeks.map((week, wi) => (
                <div key={wi} className="grid grid-cols-7 gap-1">
                  {week.map((day, di) => {
                    if (day === null) return <div key={di} className="h-20" />
                    const key = `${year}-${String(month + 1).padStart(2, '0')}-${String(day).padStart(2, '0')}`
                    const isToday = key === todayStr
                    const isSelected = key === selectedDate
                    const dayTasks = tasksByDate[key] || []
                    const dayFollowUps = followUpsByDate[key] || []
                    const hasOverdue = dayTasks.some((t) => t.status !== 'done' && key < todayStr)
                    const totalItems = dayTasks.length + dayFollowUps.length

                    return (
                      <button
                        key={di}
                        onClick={() => setSelectedDate(key)}
                        className={`h-20 rounded-md border text-left p-1.5 transition-all ${
                          isSelected
                            ? 'border-(--accent-line) bg-(--accent)/8'
                            : isToday
                            ? 'border-(--accent-line) bg-(--surface-2)'
                            : 'border-(--hairline-2)/20 bg-(--surface)/15 hover:bg-(--surface-2)/20'
                        }`}
                      >
                        <span className={`text-xs font-medium ${isToday ? 'text-(--accent)' : 'text-(--ink-soft)'}`}>{day}</span>
                        {totalItems > 0 && (
                          <div className="mt-1 space-y-0.5">
                            {dayTasks.length > 0 && (
                              <div className={`flex items-center gap-1 text-[9px] ${hasOverdue ? 'text-(--accent-2)' : 'text-(--accent)'}`}>
                                <ListChecks className="w-2.5 h-2.5" />
                                <span>{dayTasks.length} task{dayTasks.length !== 1 ? 's' : ''}</span>
                              </div>
                            )}
                            {dayFollowUps.length > 0 && (
                              <div className="flex items-center gap-1 text-[9px] text-(--accent)">
                                <Phone className="w-2.5 h-2.5" />
                                <span>{dayFollowUps.length} follow-up{dayFollowUps.length !== 1 ? 's' : ''}</span>
                              </div>
                            )}
                          </div>
                        )}
                      </button>
                    )
                  })}
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Day detail sidebar */}
        <div className="space-y-4">
          <div className="rounded-lg border border-(--hairline) bg-(--surface-2) overflow-hidden">
            <div className="px-4 py-3 border-b border-(--hairline-2)">
              <h3 className="text-sm font-semibold text-(--ink)">
                {new Date(selectedDate + 'T12:00:00').toLocaleDateString(undefined, { weekday: 'long', month: 'long', day: 'numeric' })}
              </h3>
              <p className="text-[10px] text-(--ink-soft) mt-0.5">
                {selectedTasks.length} task{selectedTasks.length !== 1 ? 's' : ''} · {selectedFollowUps.length} follow-up{selectedFollowUps.length !== 1 ? 's' : ''}
              </p>
            </div>

            <div className="p-3 max-h-[calc(100vh-300px)] overflow-y-auto space-y-4">
              {/* Tasks */}
              {selectedTasks.length > 0 && (
                <div>
                  <p className="text-[10px] uppercase tracking-wider text-(--accent) mb-2 flex items-center gap-1">
                    <ListChecks className="w-3 h-3" /> Tasks
                  </p>
                  <ul className="space-y-2">
                    {selectedTasks.map((t) => {
                      const overdue = selectedDate < todayStr && t.status !== 'done'
                      return (
                        <li
                          key={t.id}
                          // Deep-link to the Tasks tab on the prospect detail
                          // page. LeadDetailSalesforce reads ?tab= on mount
                          // (Bundle 6.18) and switches tabs accordingly, so
                          // the user lands on the task list instead of the
                          // default Details tab. Addresses QA report 3.13.
                          onClick={() => t.lead_id ? navigate(`${crmBase}/prospects/${t.lead_id}?tab=tasks`) : undefined}
                          className={`px-3 py-2.5 rounded-lg border text-xs ${
                            t.status === 'done'
                              ? 'border-(--ok-line) bg-(--ok-soft)'
                              : overdue
                              ? 'border-(--accent-2-line) bg-(--accent-2-soft) cursor-pointer hover:bg-(--accent-2-soft)'
                              : 'border-(--hairline-2) bg-(--surface) cursor-pointer hover:bg-(--surface-3)'
                          }`}
                        >
                          <div className="flex items-start gap-2">
                            {t.status === 'done' ? (
                              <CheckCircle2 className="w-3.5 h-3.5 mt-0.5 text-(--ok) shrink-0" />
                            ) : overdue ? (
                              <AlertTriangle className="w-3.5 h-3.5 mt-0.5 text-(--accent-2) shrink-0" />
                            ) : (
                              <CheckCircle2 className="w-3.5 h-3.5 mt-0.5 text-(--ink-mute) shrink-0" />
                            )}
                            <div className="flex-1 min-w-0">
                              <p className={`text-(--ink) truncate ${t.status === 'done' ? 'line-through text-(--ink-mute)' : ''}`}>{t.task_text}</p>
                              <div className="flex items-center gap-2 mt-0.5">
                                {t.lead_name && <span className="text-[10px] text-(--accent)">{t.lead_name}</span>}
                                {t.priority && (
                                  <span className={`text-[9px] px-1.5 py-0.5 rounded-full font-medium uppercase ${
                                    t.priority === 'high' ? 'bg-(--accent-2-soft) text-(--accent-2)' : t.priority === 'medium' ? 'bg-(--accent-soft) text-(--accent)' : 'bg-gray-500/20 text-(--ink-soft)'
                                  }`}>{t.priority}</span>
                                )}
                                {overdue && <span className="text-[9px] text-(--accent-2)">overdue</span>}
                              </div>
                            </div>
                          </div>
                        </li>
                      )
                    })}
                  </ul>
                </div>
              )}

              {/* Follow-ups */}
              {selectedFollowUps.length > 0 && (
                <div>
                  <p className="text-[10px] uppercase tracking-wider text-(--accent) mb-2 flex items-center gap-1">
                    <Phone className="w-3 h-3" /> Prospect Follow-Ups
                  </p>
                  <ul className="space-y-2">
                    {selectedFollowUps.map((l) => (
                      <li
                        key={l.id}
                        onClick={() => navigate(`${crmBase}/prospects/${l.id}`)}
                        className="px-3 py-2.5 rounded-lg border border-(--accent-line) bg-(--accent-soft) text-xs cursor-pointer hover:bg-(--accent-soft)"
                      >
                        <p className="text-(--ink) font-medium truncate">{l.contact_name || `Prospect ${l.lead_id}`}</p>
                        <div className="flex items-center gap-2 mt-0.5">
                          {l.facility_name && <span className="text-[10px] text-(--ink-soft)">{l.facility_name}</span>}
                          {l.contact_phone && <span className="text-[10px] text-(--ink-mute)">{l.contact_phone}</span>}
                        </div>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {selectedTasks.length === 0 && selectedFollowUps.length === 0 && (
                <div className="text-center py-8">
                  <CheckCircle2 className="w-8 h-8 text-(--ok)/30 mx-auto mb-2" />
                  <p className="text-xs text-(--ink-mute)">Nothing scheduled for this day.</p>
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    </CRMLayout>
  )
}
