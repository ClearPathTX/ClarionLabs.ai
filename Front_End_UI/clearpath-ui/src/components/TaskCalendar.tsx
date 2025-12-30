/**
 * TaskCalendar - Monthly calendar view for tasks
 * Shows tasks organized by due date with visual indicators
 */
import React, { useState, useEffect, useCallback } from 'react';
import {
  ChevronLeft,
  ChevronRight,
  Calendar as CalendarIcon,
  X,
  Check,
  User,
} from 'lucide-react';
import { tasksApi } from '../services/tasksApi';
import type { Task, CalendarData, DateSummary } from '../services/tasksApi';

interface TaskCalendarProps {
  onClose?: () => void;
  onTaskClick?: (task: Task) => void;
}

const MONTH_NAMES = [
  'January', 'February', 'March', 'April', 'May', 'June',
  'July', 'August', 'September', 'October', 'November', 'December'
];

const DAY_NAMES = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];

const TaskCalendar: React.FC<TaskCalendarProps> = ({ onClose, onTaskClick }) => {
  const today = new Date();
  const [currentYear, setCurrentYear] = useState(today.getFullYear());
  const [currentMonth, setCurrentMonth] = useState(today.getMonth() + 1); // 1-indexed
  const [calendarData, setCalendarData] = useState<CalendarData | null>(null);
  const [selectedDate, setSelectedDate] = useState<string | null>(null);
  const [selectedDateTasks, setSelectedDateTasks] = useState<Task[]>([]);
  const [loading, setLoading] = useState(true);
  const [dayLoading, setDayLoading] = useState(false);

  // Load calendar data for current month
  const loadCalendarData = useCallback(async () => {
    setLoading(true);
    try {
      const data = await tasksApi.getCalendarTasks(currentYear, currentMonth);
      setCalendarData(data);
    } catch (error) {
      console.error('Error loading calendar:', error);
      // Set empty calendar data on error to prevent crashes
      setCalendarData({
        year: currentYear,
        month: currentMonth,
        tasks_by_date: {},
        date_summary: {}
      });
    } finally {
      setLoading(false);
    }
  }, [currentYear, currentMonth]);

  useEffect(() => {
    loadCalendarData();
  }, [loadCalendarData]);

  // Load tasks for selected day
  const loadDayTasks = async (dateStr: string) => {
    setDayLoading(true);
    try {
      const tasks = await tasksApi.getDayTasks(dateStr);
      setSelectedDateTasks(tasks);
    } catch (error) {
      console.error('Error loading day tasks:', error);
      // Set empty array on error to prevent crashes
      setSelectedDateTasks([]);
    } finally {
      setDayLoading(false);
    }
  };

  // Handle date click
  const handleDateClick = (dateStr: string) => {
    setSelectedDate(dateStr);
    loadDayTasks(dateStr);
  };

  // Navigate months
  const goToPrevMonth = () => {
    if (currentMonth === 1) {
      setCurrentMonth(12);
      setCurrentYear(currentYear - 1);
    } else {
      setCurrentMonth(currentMonth - 1);
    }
    setSelectedDate(null);
  };

  const goToNextMonth = () => {
    if (currentMonth === 12) {
      setCurrentMonth(1);
      setCurrentYear(currentYear + 1);
    } else {
      setCurrentMonth(currentMonth + 1);
    }
    setSelectedDate(null);
  };

  const goToToday = () => {
    setCurrentYear(today.getFullYear());
    setCurrentMonth(today.getMonth() + 1);
    setSelectedDate(null);
  };

  // Generate calendar grid
  const generateCalendarDays = () => {
    const firstDayOfMonth = new Date(currentYear, currentMonth - 1, 1);
    const lastDayOfMonth = new Date(currentYear, currentMonth, 0);
    const daysInMonth = lastDayOfMonth.getDate();
    const startingDayOfWeek = firstDayOfMonth.getDay();

    const days: Array<{ day: number | null; dateStr: string | null }> = [];

    // Add empty cells for days before the first of the month
    for (let i = 0; i < startingDayOfWeek; i++) {
      days.push({ day: null, dateStr: null });
    }

    // Add days of the month
    for (let day = 1; day <= daysInMonth; day++) {
      const dateStr = `${currentYear}-${String(currentMonth).padStart(2, '0')}-${String(day).padStart(2, '0')}`;
      days.push({ day, dateStr });
    }

    return days;
  };

  // Get summary for a date
  const getDateSummary = (dateStr: string): DateSummary | null => {
    if (!calendarData || !calendarData.date_summary) return null;
    return calendarData.date_summary[dateStr] || null;
  };

  // Check if date is today
  const isToday = (dateStr: string) => {
    const todayStr = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}`;
    return dateStr === todayStr;
  };

  // Format selected date for display
  const formatSelectedDate = (dateStr: string) => {
    try {
      // Parse the date string (YYYY-MM-DD) without timezone conversion
      const [year, month, day] = dateStr.split('-').map(Number);
      const date = new Date(year, month - 1, day);
      return date.toLocaleDateString('en-US', {
        weekday: 'long',
        year: 'numeric',
        month: 'long',
        day: 'numeric'
      });
    } catch (error) {
      console.error('Error formatting date:', error);
      return dateStr;
    }
  };

  const calendarDays = generateCalendarDays();

  return (
    <div className="bg-navy-800/95 backdrop-blur-xl border border-navy-600 rounded-2xl shadow-2xl overflow-hidden">
      {/* Header */}
      <div className="flex items-center justify-between p-4 border-b border-navy-600">
        <div className="flex items-center gap-3">
          <CalendarIcon className="w-5 h-5 text-cyan-400" />
          <h2 className="text-lg font-semibold text-white">Task Calendar</h2>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={goToToday}
            className="px-3 py-1.5 text-sm bg-cyan-500/20 text-cyan-400 rounded-lg hover:bg-cyan-500/30 transition-colors"
          >
            Today
          </button>
          {onClose && (
            <button
              onClick={onClose}
              className="p-2 text-gray-400 hover:text-white hover:bg-navy-700 rounded-lg transition-colors"
            >
              <X className="w-5 h-5" />
            </button>
          )}
        </div>
      </div>

      <div className="flex">
        {/* Calendar Grid */}
        <div className="flex-1 p-4">
          {/* Month Navigation */}
          <div className="flex items-center justify-between mb-4">
            <button
              onClick={goToPrevMonth}
              className="p-2 text-gray-400 hover:text-white hover:bg-navy-700 rounded-lg transition-colors"
            >
              <ChevronLeft className="w-5 h-5" />
            </button>
            <h3 className="text-xl font-bold text-white">
              {MONTH_NAMES[currentMonth - 1]} {currentYear}
            </h3>
            <button
              onClick={goToNextMonth}
              className="p-2 text-gray-400 hover:text-white hover:bg-navy-700 rounded-lg transition-colors"
            >
              <ChevronRight className="w-5 h-5" />
            </button>
          </div>

          {/* Day Headers */}
          <div className="grid grid-cols-7 gap-1 mb-2">
            {DAY_NAMES.map((day) => (
              <div
                key={day}
                className="text-center text-sm font-medium text-gray-500 py-2"
              >
                {day}
              </div>
            ))}
          </div>

          {/* Calendar Days */}
          {loading ? (
            <div className="flex items-center justify-center h-64">
              <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-cyan-500"></div>
            </div>
          ) : (
            <div className="grid grid-cols-7 gap-1">
              {calendarDays.map((item, index) => {
                if (item.day === null) {
                  return <div key={index} className="h-20" />;
                }

                const summary = item.dateStr ? getDateSummary(item.dateStr) : null;
                const isCurrentDay = item.dateStr ? isToday(item.dateStr) : false;
                const isSelected = item.dateStr === selectedDate;

                return (
                  <button
                    key={index}
                    onClick={() => item.dateStr && handleDateClick(item.dateStr)}
                    className={`h-20 p-1 rounded-lg border transition-all text-left ${
                      isSelected
                        ? 'border-cyan-500 bg-cyan-500/20'
                        : isCurrentDay
                        ? 'border-yellow-500/50 bg-yellow-500/10'
                        : summary
                        ? 'border-navy-500 bg-navy-700/50 hover:bg-navy-600/50'
                        : 'border-transparent hover:bg-navy-700/30'
                    }`}
                  >
                    {/* Day number */}
                    <div
                      className={`text-sm font-medium mb-1 ${
                        isCurrentDay
                          ? 'text-yellow-400'
                          : isSelected
                          ? 'text-cyan-400'
                          : 'text-gray-300'
                      }`}
                    >
                      {item.day}
                    </div>

                    {/* Task indicators */}
                    {summary && (
                      <div className="flex flex-col gap-0.5">
                        {/* Task count badge */}
                        <div className="flex items-center gap-1">
                          {summary.is_overdue && (
                            <span className="w-2 h-2 rounded-full bg-red-500" title="Overdue" />
                          )}
                          {summary.has_high_priority && !summary.is_overdue && (
                            <span className="w-2 h-2 rounded-full bg-orange-500" title="High priority" />
                          )}
                          <span className="text-xs text-gray-400">
                            {summary.pending > 0 && (
                              <span className="text-cyan-400">{summary.pending}</span>
                            )}
                            {summary.pending > 0 && summary.completed > 0 && '/'}
                            {summary.completed > 0 && (
                              <span className="text-green-400">{summary.completed}</span>
                            )}
                          </span>
                        </div>
                      </div>
                    )}
                  </button>
                );
              })}
            </div>
          )}

          {/* Legend */}
          <div className="flex items-center gap-4 mt-4 text-xs text-gray-500">
            <div className="flex items-center gap-1">
              <span className="w-2 h-2 rounded-full bg-red-500" />
              <span>Overdue</span>
            </div>
            <div className="flex items-center gap-1">
              <span className="w-2 h-2 rounded-full bg-orange-500" />
              <span>High Priority</span>
            </div>
            <div className="flex items-center gap-1">
              <span className="text-cyan-400">N</span>
              <span>Pending</span>
            </div>
            <div className="flex items-center gap-1">
              <span className="text-green-400">N</span>
              <span>Completed</span>
            </div>
          </div>
        </div>

        {/* Day Detail Panel */}
        {selectedDate && (
          <div className="w-80 border-l border-navy-600 p-4 bg-navy-900/50">
            <div className="flex items-center justify-between mb-4">
              <h3 className="font-semibold text-white text-sm">
                {formatSelectedDate(selectedDate)}
              </h3>
              <button
                onClick={() => setSelectedDate(null)}
                className="p-1 text-gray-500 hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {dayLoading ? (
              <div className="flex items-center justify-center h-32">
                <div className="animate-spin rounded-full h-6 w-6 border-b-2 border-cyan-500"></div>
              </div>
            ) : selectedDateTasks.length === 0 ? (
              <div className="text-center py-8 text-gray-500">
                <CalendarIcon className="w-10 h-10 mx-auto mb-2 opacity-50" />
                <p className="text-sm">No tasks due this day</p>
              </div>
            ) : (
              <div className="space-y-2 max-h-96 overflow-y-auto">
                {selectedDateTasks.map((task) => (
                  <div
                    key={task.id}
                    onClick={() => onTaskClick?.(task)}
                    className={`p-3 rounded-lg border transition-all cursor-pointer ${
                      task.status === 'done'
                        ? 'bg-green-500/10 border-green-500/30'
                        : 'bg-navy-800 border-navy-600 hover:border-cyan-500/50'
                    }`}
                  >
                    {/* Task header */}
                    <div className="flex items-start gap-2">
                      <div
                        className={`flex-shrink-0 w-5 h-5 rounded-full border-2 flex items-center justify-center ${
                          task.status === 'done'
                            ? 'bg-green-500 border-green-500'
                            : 'border-gray-500'
                        }`}
                      >
                        {task.status === 'done' && (
                          <Check className="w-3 h-3 text-white" />
                        )}
                      </div>
                      <div className="flex-1 min-w-0">
                        <p
                          className={`text-sm ${
                            task.status === 'done'
                              ? 'text-gray-500 line-through'
                              : 'text-white'
                          }`}
                        >
                          {task.task_text}
                        </p>

                        {/* Meta info */}
                        <div className="flex items-center gap-2 mt-1">
                          {task.priority && (
                            <span
                              className={`px-1.5 py-0.5 rounded text-xs font-medium ${
                                task.priority === 'high'
                                  ? 'bg-red-500/20 text-red-400'
                                  : task.priority === 'medium'
                                  ? 'bg-yellow-500/20 text-yellow-400'
                                  : 'bg-blue-500/20 text-blue-400'
                              }`}
                            >
                              {task.priority}
                            </span>
                          )}
                          {task.assignee_name && (
                            <span className="flex items-center gap-1 text-xs text-cyan-400">
                              <User className="w-3 h-3" />
                              {task.assignee_name}
                            </span>
                          )}
                        </div>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
};

export default TaskCalendar;
