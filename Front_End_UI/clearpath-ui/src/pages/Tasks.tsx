/**
 * Tasks - Calm, Decision-Supportive Task Management
 *
 * Views:
 * - My Tasks: Today / Upcoming / Someday / Done
 * - Assigned to Me: Tasks others assigned to me
 *
 * Design Principles:
 * - Calm, predictable, lightweight
 * - Strong typography, generous whitespace
 * - Clear affordances, subtle colors
 */
import React, { useState, useEffect, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Plus,
  Check,
  Calendar,
  CalendarDays,
  Sun,
  Archive,
  MoreHorizontal,
  Trash2,
  Edit3,
  Inbox,
  CheckCircle2,
  AlertCircle,
  X,
  UserPlus,
  User,
  Users,
  Search,
  Filter,
  Zap,
  Keyboard,
  Eye,
  EyeOff,
  CheckSquare,
  Loader2,
  AlertTriangle,
  Clock,
  ChevronDown,
  ChevronRight,
  Info,
  ExternalLink,
} from 'lucide-react';
import { ProfileButton } from '../components/ProfileButton';
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from '../components/ui/Select';
import { tasksApi } from '../services/tasksApi';
import type { Task, TasksOverview, TeamMember, TaskCreate } from '../services/tasksApi';
import TaskCalendar from '../components/TaskCalendar';

type ViewType = 'my-tasks' | 'assigned-to-me';
type BucketType = 'today' | 'upcoming' | 'someday' | 'done' | 'inbox';

const Tasks: React.FC = () => {
  const navigate = useNavigate();

  // State
  const [overview, setOverview] = useState<TasksOverview | null>(null);
  const [teamMembers, setTeamMembers] = useState<TeamMember[]>([]);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [toast, setToast] = useState<{ message: string; type: 'success' | 'error' | 'info' } | null>(null);

  // View state
  const [activeView, setActiveView] = useState<ViewType>('my-tasks');
  const [activeBucket, setActiveBucket] = useState<BucketType>('today');

  // New task input
  const [newTaskText, setNewTaskText] = useState('');
  const [isAddingTask, setIsAddingTask] = useState(false);
  const [newTaskAssignee, setNewTaskAssignee] = useState<number | null>(null);
  const [newTaskDescription, setNewTaskDescription] = useState('');
  const [newTaskPriority, setNewTaskPriority] = useState<'low' | 'medium' | 'high' | ''>('');
  const [newTaskDueDate, setNewTaskDueDate] = useState('');
  const [newTaskBucket, setNewTaskBucket] = useState<'today' | 'upcoming' | 'someday'>('today');
  const [newTaskTags, setNewTaskTags] = useState('');

  // Edit task
  const [editingTaskId, setEditingTaskId] = useState<number | null>(null);
  const [editText, setEditText] = useState('');

  // Task menu
  const [menuTaskId, setMenuTaskId] = useState<number | null>(null);

  // Assign modal
  const [assigningTaskId, setAssigningTaskId] = useState<number | null>(null);

  // Delete confirmation
  const [deleteConfirmTaskId, setDeleteConfirmTaskId] = useState<number | null>(null);

  // Meeting detail modal
  const [meetingDetailTask, setMeetingDetailTask] = useState<Task | null>(null);

  // Search and filter
  const [searchQuery, setSearchQuery] = useState('');
  const [filterPriority, setFilterPriority] = useState<'all' | 'low' | 'medium' | 'high'>('all');
  const [showFilters, setShowFilters] = useState(false);

  // UI enhancements
  const [focusMode, setFocusMode] = useState(false);
  const [quickAddText, setQuickAddText] = useState('');
  const [showKeyboardHelp, setShowKeyboardHelp] = useState(false);
  const [recentlyCompleted, setRecentlyCompleted] = useState<number | null>(null);
  const [showCalendar, setShowCalendar] = useState(false);

  // Multi-select
  const [selectedTaskIds, setSelectedTaskIds] = useState<Set<number>>(new Set());
  const [isSelectionMode, setIsSelectionMode] = useState(false);

  // Collapsible sections
  const [isDoneCollapsed, setIsDoneCollapsed] = useState(false);

  // Toast helper
  const showToast = useCallback((message: string, type: 'success' | 'error' | 'info' = 'info') => {
    setToast({ message, type });
    setTimeout(() => setToast(null), 3000);
  }, []);

  // Helper: Get due date status
  const getDueDateStatus = (dueDate: string | null | undefined) => {
    if (!dueDate) return null;

    const due = new Date(dueDate);
    const today = new Date();
    today.setHours(0, 0, 0, 0);
    due.setHours(0, 0, 0, 0);

    const diffTime = due.getTime() - today.getTime();
    const diffDays = Math.ceil(diffTime / (1000 * 60 * 60 * 24));

    if (diffDays < 0) return { status: 'overdue', days: Math.abs(diffDays), color: 'text-red-400', bgColor: 'bg-red-500/10', borderColor: 'border-red-500/30' };
    if (diffDays === 0) return { status: 'today', days: 0, color: 'text-amber-400', bgColor: 'bg-amber-500/10', borderColor: 'border-amber-500/30' };
    if (diffDays <= 3) return { status: 'soon', days: diffDays, color: 'text-yellow-400', bgColor: 'bg-yellow-500/10', borderColor: 'border-yellow-500/30' };
    return { status: 'future', days: diffDays, color: 'text-gray-400', bgColor: 'bg-gray-500/10', borderColor: 'border-gray-500/20' };
  };

  // Helper: Get priority color
  const getPriorityColor = (priority: string | null | undefined) => {
    if (!priority) return '';
    switch (priority) {
      case 'high': return 'border-l-4 border-l-red-500';
      case 'medium': return 'border-l-4 border-l-yellow-500';
      case 'low': return 'border-l-4 border-l-gray-500';
      default: return '';
    }
  };

  // Load data
  const loadData = useCallback(async () => {
    try {
      const [overviewData, membersData] = await Promise.all([
        tasksApi.getOverview(),
        tasksApi.getTeamMembers(),
      ]);
      setOverview(overviewData);
      setTeamMembers(membersData);
    } catch (error) {
      console.error('Error loading tasks:', error);
    } finally {
      setLoading(false);
    }
  }, []);

  // Sync Fireflies in background
  const syncFireflies = useCallback(async () => {
    try {
      const result = await tasksApi.syncFireflies();
      if (result.new_tasks > 0) {
        // Reload data to show new tasks
        await loadData();
      }
    } catch (error) {
      // Silently fail - don't show error to user
      console.error('Fireflies sync error:', error);
    }
  }, [loadData]);

  useEffect(() => {
    loadData();
    // Auto-sync Fireflies on load
    syncFireflies();
  }, [loadData, syncFireflies]);

  // Keyboard shortcuts
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      // Don't trigger if typing in an input
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement) {
        return;
      }

      switch (e.key) {
        case 'n':
          e.preventDefault();
          setIsAddingTask(true);
          break;
        case '?':
          e.preventDefault();
          setShowKeyboardHelp(prev => !prev);
          break;
        case 'f':
          e.preventDefault();
          setFocusMode(prev => !prev);
          break;
        case '1':
          e.preventDefault();
          setActiveBucket('today');
          setActiveView('my-tasks');
          break;
        case '2':
          e.preventDefault();
          setActiveBucket('upcoming');
          setActiveView('my-tasks');
          break;
        case '3':
          e.preventDefault();
          setActiveBucket('someday');
          setActiveView('my-tasks');
          break;
        case 'Escape':
          setIsAddingTask(false);
          setEditingTaskId(null);
          setMenuTaskId(null);
          setAssigningTaskId(null);
          setShowKeyboardHelp(false);
          break;
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, []);

  // Reset new task form
  const resetNewTaskForm = () => {
    setNewTaskText('');
    setNewTaskAssignee(null);
    setNewTaskDescription('');
    setNewTaskPriority('');
    setNewTaskDueDate('');
    setNewTaskBucket('today');
    setNewTaskTags('');
    setIsAddingTask(false);
  };

  // Create task
  const handleCreateTask = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newTaskText.trim()) return;

    try {
      const data: TaskCreate = {
        task_text: newTaskText.trim(),
        description: newTaskDescription.trim() || undefined,
        status: 'active',
        bucket: newTaskBucket,
        priority: newTaskPriority || undefined,
        due_date: newTaskDueDate || undefined,
        assignee_id: newTaskAssignee || undefined,
        tags: newTaskTags.trim() ? newTaskTags.split(',').map(t => t.trim()).filter(t => t) : undefined,
      };
      await tasksApi.createTask(data);
      resetNewTaskForm();
      loadData();
    } catch (error) {
      console.error('Error creating task:', error);
    }
  };

  // Complete task with animation
  const handleComplete = async (taskId: number, isCompleted: boolean) => {
    try {
      if (isCompleted) {
        await tasksApi.uncompleteTask(taskId);
      } else {
        // Show completion animation
        setRecentlyCompleted(taskId);
        await tasksApi.completeTask(taskId);
        // Clear animation after delay
        setTimeout(() => setRecentlyCompleted(null), 600);
      }
      loadData();
    } catch (error) {
      console.error('Error updating task:', error);
    }
  };

  // Quick add task (inline)
  const handleQuickAdd = async (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter' && quickAddText.trim()) {
      try {
        await tasksApi.createTask({
          task_text: quickAddText.trim(),
          status: 'active',
          bucket: activeBucket === 'done' || activeBucket === 'inbox' ? 'today' : activeBucket,
        });
        setQuickAddText('');
        loadData();
      } catch (error) {
        console.error('Error creating task:', error);
      }
    }
  };

  // Move task
  const handleMove = async (taskId: number, bucket: 'today' | 'upcoming' | 'someday') => {
    try {
      await tasksApi.moveTask(taskId, bucket);
      setMenuTaskId(null);
      loadData();
    } catch (error) {
      console.error('Error moving task:', error);
    }
  };

  // Delete task - show confirmation first
  const handleDeleteClick = (taskId: number) => {
    setDeleteConfirmTaskId(taskId);
    setMenuTaskId(null);
  };

  // Confirm delete
  const handleDeleteConfirm = async () => {
    if (!deleteConfirmTaskId) return;
    try {
      await tasksApi.deleteTask(deleteConfirmTaskId);
      setDeleteConfirmTaskId(null);
      loadData();
    } catch (error) {
      console.error('Error deleting task:', error);
    }
  };

  // Edit task
  const handleEdit = async (taskId: number) => {
    if (!editText.trim()) return;
    try {
      await tasksApi.updateTask(taskId, { task_text: editText.trim() });
      setEditingTaskId(null);
      setEditText('');
      loadData();
    } catch (error) {
      console.error('Error updating task:', error);
    }
  };

  // Assign task
  const handleAssign = async (taskId: number, assigneeId: number | null) => {
    try {
      await tasksApi.updateTask(taskId, { assignee_id: assigneeId || undefined });
      setAssigningTaskId(null);
      loadData();
    } catch (error) {
      console.error('Error assigning task:', error);
    }
  };

  // Activate inbox task
  const handleActivate = async (taskId: number, bucket: 'today' | 'upcoming' | 'someday' = 'today') => {
    console.log(`Activating task ${taskId} to bucket: ${bucket}`);
    try {
      await tasksApi.activateTask(taskId, bucket);
      console.log('Task activated successfully, reloading data...');
      const bucketLabel = bucket === 'today' ? 'Today' : bucket === 'upcoming' ? 'Upcoming' : 'Someday';
      showToast(`✓ Task moved to ${bucketLabel}`, 'success');
      await loadData();
    } catch (error: any) {
      console.error('Error activating task:', error);
      showToast(`✗ Failed to activate task`, 'error');
    }
  };

  // Multi-select helpers
  const toggleTaskSelection = (taskId: number) => {
    setSelectedTaskIds((prev) => {
      const newSet = new Set(prev);
      if (newSet.has(taskId)) {
        newSet.delete(taskId);
      } else {
        newSet.add(taskId);
      }
      // Auto-disable selection mode if nothing selected
      if (newSet.size === 0) {
        setIsSelectionMode(false);
      }
      return newSet;
    });
  };

  const selectAllTasks = () => {
    const tasks = getActiveTasks();
    setSelectedTaskIds(new Set(tasks.map((t) => t.id)));
  };

  const clearSelection = () => {
    setSelectedTaskIds(new Set());
    setIsSelectionMode(false);
  };

  // Bulk actions
  const handleBulkComplete = async () => {
    if (selectedTaskIds.size === 0) return;
    try {
      await tasksApi.bulkAction(Array.from(selectedTaskIds), 'complete');
      clearSelection();
      loadData();
    } catch (error) {
      console.error('Error completing tasks:', error);
    }
  };

  const handleBulkDelete = async () => {
    if (selectedTaskIds.size === 0) return;
    try {
      await tasksApi.bulkAction(Array.from(selectedTaskIds), 'delete');
      clearSelection();
      loadData();
    } catch (error) {
      console.error('Error deleting tasks:', error);
    }
  };

  // Get bucket icon
  const getBucketIcon = (bucket: BucketType) => {
    switch (bucket) {
      case 'inbox':
        return <Inbox className="w-5 h-5" />;
      case 'today':
        return <Sun className="w-5 h-5" />;
      case 'upcoming':
        return <Calendar className="w-5 h-5" />;
      case 'someday':
        return <Archive className="w-5 h-5" />;
      case 'done':
        return <CheckCircle2 className="w-5 h-5" />;
    }
  };

  // Get bucket label
  const getBucketLabel = (bucket: BucketType) => {
    switch (bucket) {
      case 'inbox':
        return 'Inbox';
      case 'today':
        return 'Today';
      case 'upcoming':
        return 'Upcoming';
      case 'someday':
        return 'Someday';
      case 'done':
        return 'Done';
    }
  };

  // Get active tasks for current bucket with filtering
  const getActiveTasks = (): Task[] => {
    if (!overview) return [];
    let tasks: Task[] = [];
    if (activeView === 'assigned-to-me') {
      tasks = overview.assigned_to_me;
    } else {
      tasks = overview.my_tasks[activeBucket] || [];
    }

    // Apply search filter
    if (searchQuery.trim()) {
      const query = searchQuery.toLowerCase();
      tasks = tasks.filter(
        (task) =>
          task.task_text.toLowerCase().includes(query) ||
          task.description?.toLowerCase().includes(query) ||
          task.tags.some((tag) => tag.toLowerCase().includes(query))
      );
    }

    // Apply priority filter
    if (filterPriority !== 'all') {
      tasks = tasks.filter((task) => task.priority === filterPriority);
    }

    return tasks;
  };

  // Get task being deleted (for confirmation modal)
  const taskToDelete = deleteConfirmTaskId
    ? [...(overview?.assigned_to_me || []), ...(overview?.my_tasks.today || []), ...(overview?.my_tasks.upcoming || []), ...(overview?.my_tasks.someday || []), ...(overview?.my_tasks.inbox || []), ...(overview?.my_tasks.done || [])].find(
        (t) => t.id === deleteConfirmTaskId
      )
    : null;

  // Get bucket count
  const getBucketCount = (bucket: BucketType) => {
    if (!overview) return 0;
    return overview.my_tasks[bucket]?.length || 0;
  };

  // Progress Ring Component
  const ProgressRing: React.FC<{ progress: number; size?: number; strokeWidth?: number }> = ({
    progress,
    size = 80,
    strokeWidth = 6,
  }) => {
    const radius = (size - strokeWidth) / 2;
    const circumference = radius * 2 * Math.PI;
    const offset = circumference - (progress / 100) * circumference;

    return (
      <div className="relative" style={{ width: size, height: size }}>
        <svg className="transform -rotate-90" width={size} height={size}>
          {/* Background circle */}
          <circle
            cx={size / 2}
            cy={size / 2}
            r={radius}
            stroke="currentColor"
            strokeWidth={strokeWidth}
            fill="none"
            className="text-navy-700"
          />
          {/* Progress circle */}
          <circle
            cx={size / 2}
            cy={size / 2}
            r={radius}
            stroke="currentColor"
            strokeWidth={strokeWidth}
            fill="none"
            strokeLinecap="round"
            className="text-cyan-500 transition-all duration-500 ease-out"
            style={{
              strokeDasharray: circumference,
              strokeDashoffset: offset,
            }}
          />
        </svg>
        {/* Center text */}
        <div className="absolute inset-0 flex items-center justify-center">
          <span className="text-lg font-bold text-white">{Math.round(progress)}%</span>
        </div>
      </div>
    );
  };

  // Task item component
  const TaskItem: React.FC<{ task: Task; showAssignee?: boolean; showCreator?: boolean }> = ({
    task,
    showAssignee = false,
    showCreator = false,
  }) => {
    const isCompleted = task.status === 'done';
    const isEditing = editingTaskId === task.id;
    const showMenu = menuTaskId === task.id;
    const isAnimating = recentlyCompleted === task.id;
    const isSelected = selectedTaskIds.has(task.id);
    const dueDateStatus = getDueDateStatus(task.due_date);
    const priorityBorder = getPriorityColor(task.priority);

    return (
      <div
        className={`group relative flex items-start gap-3 p-4 rounded-xl transition-all duration-200 ${priorityBorder} ${
          isSelected
            ? 'bg-orange-500/20 border border-orange-500/50'
            : isCompleted
            ? 'bg-navy-800/30 opacity-60'
            : isAnimating
            ? 'bg-green-500/20 scale-[0.98]'
            : 'bg-navy-800/50 hover:bg-navy-700/50'
        }`}
      >
        {/* Selection checkbox - only in selection mode */}
        {isSelectionMode && (
          <button
            type="button"
            onClick={(e) => {
              e.preventDefault();
              e.stopPropagation();
              toggleTaskSelection(task.id);
            }}
            className={`flex-shrink-0 mt-0.5 w-6 h-6 rounded border-2 flex items-center justify-center transition-all ${
              isSelected
                ? 'bg-orange-500 border-orange-500 text-white'
                : 'border-gray-500 hover:border-orange-400'
            }`}
          >
            {isSelected && <Check className="w-4 h-4" />}
          </button>
        )}

        {/* Checkbox with animation */}
        <button
          onClick={() => handleComplete(task.id, isCompleted)}
          className={`flex-shrink-0 mt-0.5 w-6 h-6 rounded-full border-2 flex items-center justify-center transition-all duration-300 ${
            isCompleted || isAnimating
              ? 'bg-green-500 border-green-500 text-white scale-110'
              : 'border-gray-500 hover:border-cyan-400 hover:bg-cyan-400/10'
          }`}
        >
          {(isCompleted || isAnimating) && (
            <Check className={`w-4 h-4 ${isAnimating ? 'animate-bounce' : ''}`} />
          )}
        </button>

        {/* Task content */}
        <div className="flex-1 min-w-0">
          {isEditing ? (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                handleEdit(task.id);
              }}
              className="flex gap-2"
            >
              <input
                type="text"
                value={editText}
                onChange={(e) => setEditText(e.target.value)}
                className="flex-1 bg-navy-700 border border-navy-600 rounded-lg px-3 py-1.5 text-white focus:outline-none focus:border-cyan-500"
                autoFocus
              />
              <button
                type="submit"
                className="px-3 py-1.5 bg-cyan-500 text-white rounded-lg hover:bg-cyan-400"
              >
                Save
              </button>
              <button
                type="button"
                onClick={() => {
                  setEditingTaskId(null);
                  setEditText('');
                }}
                className="px-3 py-1.5 bg-navy-600 text-gray-300 rounded-lg hover:bg-navy-500"
              >
                Cancel
              </button>
            </form>
          ) : (
            <>
              <p
                className={`text-base ${
                  isCompleted ? 'line-through text-gray-500' : 'text-white'
                }`}
              >
                {task.task_text}
              </p>

              {/* Description - Truncated preview, hide for Fireflies tasks */}
              {task.description && task.source !== 'fireflies' && (
                <p className="mt-1 text-sm text-gray-400 line-clamp-2">
                  {task.description.length > 150
                    ? `${task.description.substring(0, 150)}...`
                    : task.description}
                </p>
              )}

              {/* Fireflies meeting info */}
              {task.source === 'fireflies' && (
                <div className="mt-1.5 flex items-center gap-2">
                  <button
                    onClick={() => setMeetingDetailTask(task)}
                    className="flex items-center gap-1 px-2 py-0.5 rounded bg-cyan-500/10 border border-cyan-500/30 hover:bg-cyan-500/20 transition-colors"
                  >
                    <Zap className="w-3 h-3 text-cyan-400" />
                    <span className="text-xs text-cyan-400">From Meeting</span>
                    <Info className="w-3 h-3 text-cyan-400 ml-1" />
                  </button>
                  {task.source_context && (
                    <span className="text-xs text-gray-400 italic">"{task.source_context}"</span>
                  )}
                </div>
              )}

              {/* Meta info */}
              <div className="flex items-center gap-3 mt-1.5 text-sm text-gray-400 flex-wrap">
                {dueDateStatus && (
                  <span
                    className={`flex items-center gap-1 px-2 py-0.5 rounded ${dueDateStatus.bgColor} ${dueDateStatus.color} border ${dueDateStatus.borderColor}`}
                  >
                    {dueDateStatus.status === 'overdue' && <AlertTriangle className="w-3.5 h-3.5" />}
                    {dueDateStatus.status === 'today' && <Clock className="w-3.5 h-3.5" />}
                    {dueDateStatus.status === 'soon' && <Calendar className="w-3.5 h-3.5" />}
                    {dueDateStatus.status === 'future' && <Calendar className="w-3.5 h-3.5" />}
                    {dueDateStatus.status === 'overdue' && `${dueDateStatus.days}d overdue`}
                    {dueDateStatus.status === 'today' && 'Due today'}
                    {dueDateStatus.status === 'soon' && `Due in ${dueDateStatus.days}d`}
                    {dueDateStatus.status === 'future' && new Date(task.due_date!).toLocaleDateString('en-US', { month: 'short', day: 'numeric' })}
                  </span>
                )}
                {task.priority && (
                  <span
                    className={`px-2 py-0.5 rounded text-xs font-medium ${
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
                {showAssignee && task.assignee_name && (
                  <span className="flex items-center gap-1 text-cyan-400">
                    <User className="w-3.5 h-3.5" />
                    {task.assignee_name}
                  </span>
                )}
                {showCreator && task.creator_name && (
                  <span className="flex items-center gap-1 text-purple-400">
                    <UserPlus className="w-3.5 h-3.5" />
                    From: {task.creator_name}
                  </span>
                )}
                {task.tags.length > 0 && (
                  <span className="text-gray-500">
                    {task.tags.map((tag) => `#${tag}`).join(' ')}
                  </span>
                )}
              </div>
            </>
          )}
        </div>

        {/* Actions */}
        {!isEditing && (
          <div className="flex-shrink-0 flex items-center gap-1">
            {/* Quick edit button - always visible */}
            <button
              onClick={() => {
                setEditingTaskId(task.id);
                setEditText(task.task_text);
              }}
              className="p-2 rounded-lg hover:bg-navy-600 text-gray-400 hover:text-white transition-colors"
              title="Edit task"
            >
              <Edit3 className="w-4 h-4" />
            </button>
            {/* Assign button */}
            <button
              onClick={() => setAssigningTaskId(task.id)}
              className="p-2 rounded-lg hover:bg-navy-600 text-gray-400 hover:text-cyan-400 transition-colors"
              title="Assign to team member"
            >
              <UserPlus className="w-4 h-4" />
            </button>
            {/* Quick delete button */}
            <button
              onClick={() => handleDeleteClick(task.id)}
              className="p-2 rounded-lg hover:bg-red-500/20 text-gray-400 hover:text-red-400 transition-colors"
              title="Delete task"
            >
              <Trash2 className="w-4 h-4" />
            </button>
            <button
              onClick={() => setMenuTaskId(showMenu ? null : task.id)}
              className="p-2 rounded-lg hover:bg-navy-600 text-gray-400 hover:text-white transition-colors"
              title="More options"
            >
              <MoreHorizontal className="w-5 h-5" />
            </button>

            {/* Dropdown menu */}
            {showMenu && (
              <div className="absolute right-0 top-full mt-1 z-20 bg-navy-800 border border-navy-600 rounded-xl shadow-xl py-2 min-w-[180px]">
                <div className="px-4 py-2 text-xs font-medium text-gray-500 uppercase tracking-wider">
                  Move to
                </div>
                <button
                  onClick={() => handleMove(task.id, 'today')}
                  className="w-full flex items-center gap-3 px-4 py-2.5 text-left text-gray-300 hover:bg-navy-700 hover:text-white"
                >
                  <Sun className="w-4 h-4" />
                  Move to Today
                </button>
                <button
                  onClick={() => handleMove(task.id, 'upcoming')}
                  className="w-full flex items-center gap-3 px-4 py-2.5 text-left text-gray-300 hover:bg-navy-700 hover:text-white"
                >
                  <Calendar className="w-4 h-4" />
                  Move to Upcoming
                </button>
                <button
                  onClick={() => handleMove(task.id, 'someday')}
                  className="w-full flex items-center gap-3 px-4 py-2.5 text-left text-gray-300 hover:bg-navy-700 hover:text-white"
                >
                  <Archive className="w-4 h-4" />
                  Move to Someday
                </button>
              </div>
            )}
          </div>
        )}

        {/* Assign modal */}
        {assigningTaskId === task.id && (
          <div className="absolute right-0 top-full mt-1 z-30 bg-navy-800 border border-cyan-500/30 rounded-xl shadow-xl py-2 min-w-[220px]">
            <div className="px-4 py-2 text-sm font-medium text-gray-300 border-b border-navy-600">
              Assign to:
            </div>
            <button
              onClick={() => handleAssign(task.id, null)}
              className="w-full flex items-center gap-3 px-4 py-2.5 text-left text-gray-300 hover:bg-navy-700 hover:text-white"
            >
              <X className="w-4 h-4" />
              Unassign
            </button>
            {teamMembers.map((member) => (
              <button
                key={member.id}
                onClick={() => handleAssign(task.id, member.id)}
                className={`w-full flex items-center gap-3 px-4 py-2.5 text-left hover:bg-navy-700 ${
                  task.assignee_id === member.id
                    ? 'text-cyan-400 bg-cyan-500/10'
                    : 'text-gray-300 hover:text-white'
                }`}
              >
                <User className="w-4 h-4" />
                {member.full_name}
                {member.is_current_user && (
                  <span className="text-xs text-gray-500">(me)</span>
                )}
              </button>
            ))}
          </div>
        )}
      </div>
    );
  };

  // Inbox task item (needs activation)
  const InboxTaskItem: React.FC<{ task: Task }> = ({ task }) => {
    const [isActivating, setIsActivating] = React.useState(false);

    const handleActivateWithFeedback = async (bucket: 'today' | 'upcoming' | 'someday') => {
      setIsActivating(true);
      try {
        await handleActivate(task.id, bucket);
      } finally {
        setIsActivating(false);
      }
    };

    return (
      <div className={`group relative flex items-start gap-3 p-4 rounded-xl bg-gradient-to-r from-cyan-500/10 to-blue-500/10 border border-cyan-500/20 hover:border-cyan-500/40 transition-all duration-200 ${isActivating ? 'opacity-50' : ''}`}>
        <div className="flex-shrink-0 mt-0.5 w-6 h-6 rounded-full bg-cyan-500/20 flex items-center justify-center">
          <Inbox className="w-4 h-4 text-cyan-400" />
        </div>

        <div className="flex-1 min-w-0">
          <p className="text-base text-white">{task.task_text}</p>
          {task.source_context && (
            <p className="mt-1 text-sm text-gray-400 italic">
              "{task.source_context}"
            </p>
          )}
          {task.source === 'fireflies' && (
            <div className="mt-1 flex items-center gap-1">
              <Zap className="w-3 h-3 text-cyan-400" />
              <span className="text-xs text-cyan-400">From Meeting</span>
            </div>
          )}
        </div>

        <div className="flex-shrink-0 flex items-center gap-2">
          <button
            onClick={() => handleActivateWithFeedback('today')}
            disabled={isActivating}
            className="px-3 py-1.5 bg-cyan-500 text-white text-sm rounded-lg hover:bg-cyan-400 transition-colors flex items-center gap-1 disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {isActivating ? (
              <>
                <Loader2 className="w-4 h-4 animate-spin" />
                Moving...
              </>
            ) : (
              <>
                <Sun className="w-4 h-4" />
                Today
              </>
            )}
          </button>
          <button
            onClick={() => handleActivateWithFeedback('upcoming')}
            disabled={isActivating}
            className="px-3 py-1.5 bg-navy-600 text-gray-300 text-sm rounded-lg hover:bg-navy-500 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
          >
            Later
          </button>
          <button
            onClick={() => handleDeleteClick(task.id)}
            disabled={isActivating}
            className="p-1.5 text-gray-500 hover:text-red-400 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      </div>
    );
  };

  if (loading) {
    return (
      <div className="min-h-screen hexagon-bg flex items-center justify-center">
        <div className="text-center">
          <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-cyan-500 mx-auto mb-4"></div>
          <p className="text-gray-400">Loading tasks...</p>
        </div>
      </div>
    );
  }

  const stats = overview?.stats;

  return (
    <div className="min-h-screen hexagon-bg">
      {/* Header */}
      <header className="bg-gradient-to-r from-navy-900/95 via-navy-800/95 to-navy-900/95 backdrop-blur-xl border-b border-cyan-500/20 px-6 py-4 sticky top-0 z-50">
        <div className="max-w-6xl mx-auto flex items-center justify-between">
          <div className="flex items-center gap-4">
            {/* Logo - click to go back to Command Center */}
            <button
              onClick={() => navigate('/home')}
              className="relative group"
              title="Back to Command Center"
            >
              <div className="absolute -inset-1 bg-gradient-to-r from-cyan-500 to-blue-600 rounded-xl opacity-30 group-hover:opacity-50 blur transition duration-300"></div>
              <img src="/clearpath-logo.png" alt="ClarionLabs.AI Logo" className="relative h-10 w-10 object-contain" />
            </button>
            <div>
              <h1 className="text-2xl font-bold text-white">Tasks</h1>
              <p className="text-sm text-gray-400">
                {stats?.my_completed_today || 0} completed today
              </p>
            </div>
          </div>
          <div className="flex items-center gap-3">
            <button
              onClick={async () => {
                setSyncing(true);
                try {
                  const result = await tasksApi.syncFireflies();
                  if (result.new_tasks > 0) {
                    showToast(`✓ Synced ${result.new_tasks} new task${result.new_tasks > 1 ? 's' : ''} from Fireflies`, 'success');
                    await loadData();
                  } else {
                    showToast('✓ Sync complete - no new tasks', 'info');
                  }
                } catch (error: any) {
                  console.error('Fireflies sync error:', error);
                  const errorMessage = error.response?.data?.detail || 'Failed to sync with Fireflies. Please try again later.';
                  showToast(`✗ ${errorMessage}`, 'error');
                } finally {
                  setSyncing(false);
                }
              }}
              disabled={syncing}
              className="flex items-center gap-2 px-3 py-2 bg-cyan-500/10 text-cyan-400 text-sm rounded-lg hover:bg-cyan-500/20 transition-colors border border-cyan-500/20 disabled:opacity-50 disabled:cursor-not-allowed"
              title="Sync tasks from Fireflies meetings"
            >
              {syncing ? (
                <>
                  <Loader2 className="w-4 h-4 animate-spin" />
                  Syncing...
                </>
              ) : (
                <>
                  <Zap className="w-4 h-4" />
                  Sync Fireflies
                </>
              )}
            </button>
            <ProfileButton />
          </div>
        </div>
      </header>

      {/* Main content */}
      <main className={`mx-auto px-6 py-8 transition-all duration-300 ${focusMode ? 'max-w-4xl' : 'max-w-6xl'}`}>
        <div className="flex gap-8">
          {/* Sidebar - hidden in focus mode */}
          <div className={`w-64 flex-shrink-0 transition-all duration-300 ${focusMode ? 'hidden' : ''}`}>
            {/* View Toggle */}
            <div className="mb-6 p-1 bg-navy-800/50 rounded-xl flex">
              <button
                onClick={() => {
                  setActiveView('my-tasks');
                  setActiveBucket('today');
                }}
                className={`flex-1 flex items-center justify-center gap-2 px-4 py-2.5 rounded-lg text-sm font-medium transition-all ${
                  activeView === 'my-tasks'
                    ? 'bg-cyan-500 text-white'
                    : 'text-gray-400 hover:text-white'
                }`}
              >
                <User className="w-4 h-4" />
                My Tasks
              </button>
              <button
                onClick={() => setActiveView('assigned-to-me')}
                className={`flex-1 flex items-center justify-center gap-2 px-4 py-2.5 rounded-lg text-sm font-medium transition-all ${
                  activeView === 'assigned-to-me'
                    ? 'bg-purple-500 text-white'
                    : 'text-gray-400 hover:text-white'
                }`}
              >
                <Users className="w-4 h-4" />
                Assigned
                {stats && stats.assigned_to_me_count > 0 && (
                  <span className="ml-1 px-1.5 py-0.5 bg-white/20 rounded text-xs">
                    {stats.assigned_to_me_count}
                  </span>
                )}
              </button>
            </div>

            {activeView === 'my-tasks' && (
              <nav className="space-y-1">
                {/* Inbox */}
                {getBucketCount('inbox') > 0 && (
                  <button
                    onClick={() => setActiveBucket('inbox')}
                    className={`w-full flex items-center justify-between px-4 py-3 rounded-xl transition-all ${
                      activeBucket === 'inbox'
                        ? 'bg-cyan-500/20 text-cyan-400 border border-cyan-500/30'
                        : 'text-gray-400 hover:bg-navy-800 hover:text-white'
                    }`}
                  >
                    <span className="flex items-center gap-3">
                      <Inbox className="w-5 h-5" />
                      Inbox
                    </span>
                    <span className="px-2 py-0.5 rounded-full text-sm bg-cyan-500/30 text-cyan-300">
                      {getBucketCount('inbox')}
                    </span>
                  </button>
                )}

                {getBucketCount('inbox') > 0 && <div className="border-t border-navy-700 my-3" />}

                {/* Today */}
                <button
                  onClick={() => setActiveBucket('today')}
                  className={`w-full flex items-center justify-between px-4 py-3 rounded-xl transition-all ${
                    activeBucket === 'today'
                      ? 'bg-yellow-500/20 text-yellow-400 border border-yellow-500/30'
                      : 'text-gray-400 hover:bg-navy-800 hover:text-white'
                  }`}
                >
                  <span className="flex items-center gap-3">
                    <Sun className="w-5 h-5" />
                    Today
                  </span>
                  <span className="px-2 py-0.5 rounded-full text-sm bg-navy-700 text-gray-400">
                    {getBucketCount('today')}
                  </span>
                </button>

                {/* Upcoming */}
                <button
                  onClick={() => setActiveBucket('upcoming')}
                  className={`w-full flex items-center justify-between px-4 py-3 rounded-xl transition-all ${
                    activeBucket === 'upcoming'
                      ? 'bg-blue-500/20 text-blue-400 border border-blue-500/30'
                      : 'text-gray-400 hover:bg-navy-800 hover:text-white'
                  }`}
                >
                  <span className="flex items-center gap-3">
                    <Calendar className="w-5 h-5" />
                    Upcoming
                  </span>
                  <span className="px-2 py-0.5 rounded-full text-sm bg-navy-700 text-gray-400">
                    {getBucketCount('upcoming')}
                  </span>
                </button>

                {/* Someday */}
                <button
                  onClick={() => setActiveBucket('someday')}
                  className={`w-full flex items-center justify-between px-4 py-3 rounded-xl transition-all ${
                    activeBucket === 'someday'
                      ? 'bg-purple-500/20 text-purple-400 border border-purple-500/30'
                      : 'text-gray-400 hover:bg-navy-800 hover:text-white'
                  }`}
                >
                  <span className="flex items-center gap-3">
                    <Archive className="w-5 h-5" />
                    Someday
                  </span>
                  <span className="px-2 py-0.5 rounded-full text-sm bg-navy-700 text-gray-400">
                    {getBucketCount('someday')}
                  </span>
                </button>

                <div className="border-t border-navy-700 my-3" />

                {/* Done */}
                <button
                  onClick={() => setActiveBucket('done')}
                  className={`w-full flex items-center justify-between px-4 py-3 rounded-xl transition-all ${
                    activeBucket === 'done'
                      ? 'bg-green-500/20 text-green-400 border border-green-500/30'
                      : 'text-gray-400 hover:bg-navy-800 hover:text-white'
                  }`}
                >
                  <span className="flex items-center gap-3">
                    <CheckCircle2 className="w-5 h-5" />
                    Done
                  </span>
                  <span className="px-2 py-0.5 rounded-full text-sm bg-navy-700 text-gray-400">
                    {getBucketCount('done')}
                  </span>
                </button>
              </nav>
            )}

            {/* Progress Ring & Stats */}
            {stats && (
              <div className="mt-8 space-y-4">
                {/* Progress Ring */}
                <div className="p-4 bg-navy-800/50 rounded-xl border border-navy-700">
                  <div className="flex items-center gap-4">
                    <ProgressRing
                      progress={
                        stats.my_today_count + stats.my_completed_today > 0
                          ? (stats.my_completed_today / (stats.my_today_count + stats.my_completed_today)) * 100
                          : 0
                      }
                      size={70}
                      strokeWidth={5}
                    />
                    <div>
                      <p className="text-sm text-gray-400">Today's Progress</p>
                      <p className="text-lg font-semibold text-white">
                        {stats.my_completed_today} / {stats.my_today_count + stats.my_completed_today}
                      </p>
                      <p className="text-xs text-gray-500">tasks completed</p>
                    </div>
                  </div>
                </div>

                {/* Stats */}
                <div className="p-4 bg-navy-800/50 rounded-xl border border-navy-700">
                  <h3 className="text-sm font-medium text-gray-400 mb-3">Summary</h3>
                  <div className="space-y-2">
                    <div className="flex justify-between text-sm">
                      <span className="text-gray-500">Completed today</span>
                      <span className="text-green-400 font-medium">
                        {stats.my_completed_today}
                      </span>
                    </div>
                    {stats.my_overdue > 0 && (
                      <div className="flex justify-between text-sm">
                        <span className="text-gray-500">Overdue</span>
                        <span className="text-red-400 font-medium">
                          {stats.my_overdue}
                        </span>
                      </div>
                    )}
                    {stats.assigned_to_me_count > 0 && (
                      <div className="flex justify-between text-sm">
                        <span className="text-gray-500">Assigned to me</span>
                        <span className="text-purple-400 font-medium">
                          {stats.assigned_to_me_count}
                        </span>
                      </div>
                    )}
                  </div>
                </div>

                {/* Keyboard Shortcuts Hint */}
                <button
                  onClick={() => setShowKeyboardHelp(true)}
                  className="w-full p-3 bg-navy-800/30 rounded-xl border border-navy-700 text-gray-500 hover:text-gray-300 hover:border-navy-600 transition-colors flex items-center justify-center gap-2 text-sm"
                >
                  <Keyboard className="w-4 h-4" />
                  Press ? for shortcuts
                </button>
              </div>
            )}
          </div>

          {/* Main content area */}
          <div className="flex-1">
            {/* Header */}
            <div className="flex items-center justify-between mb-6">
              <div className="flex items-center gap-3">
                {activeView === 'my-tasks' ? (
                  <>
                    <span
                      className={`p-2 rounded-xl ${
                        activeBucket === 'today'
                          ? 'bg-yellow-500/20 text-yellow-400'
                          : activeBucket === 'upcoming'
                          ? 'bg-blue-500/20 text-blue-400'
                          : activeBucket === 'someday'
                          ? 'bg-purple-500/20 text-purple-400'
                          : activeBucket === 'done'
                          ? 'bg-green-500/20 text-green-400'
                          : 'bg-cyan-500/20 text-cyan-400'
                      }`}
                    >
                      {getBucketIcon(activeBucket)}
                    </span>
                    <h2 className="text-2xl font-bold text-white">
                      {getBucketLabel(activeBucket)}
                    </h2>
                    {activeBucket === 'done' && (
                      <>
                        <span className="text-gray-400">({getActiveTasks().length})</span>
                        <button
                          onClick={() => setIsDoneCollapsed(!isDoneCollapsed)}
                          className="ml-2 p-1 rounded-lg hover:bg-navy-700 text-gray-400 hover:text-white transition-colors"
                          title={isDoneCollapsed ? 'Expand' : 'Collapse'}
                        >
                          {isDoneCollapsed ? <ChevronRight className="w-5 h-5" /> : <ChevronDown className="w-5 h-5" />}
                        </button>
                      </>
                    )}
                  </>
                ) : (
                  <>
                    <span className="p-2 rounded-xl bg-purple-500/20 text-purple-400">
                      <Users className="w-5 h-5" />
                    </span>
                    <h2 className="text-2xl font-bold text-white">Assigned to Me</h2>
                  </>
                )}
              </div>

              <div className="flex items-center gap-3">
              {/* Calendar Toggle */}
              <button
                onClick={() => setShowCalendar(!showCalendar)}
                className={`p-2 rounded-xl border transition-colors ${
                  showCalendar
                    ? 'bg-cyan-500/20 border-cyan-500/50 text-cyan-400'
                    : 'bg-navy-800 border-navy-600 text-gray-400 hover:text-white'
                }`}
                title={showCalendar ? 'Hide Calendar' : 'Show Calendar'}
              >
                <CalendarDays className="w-4 h-4" />
              </button>

              {/* Focus Mode Toggle */}
              <button
                onClick={() => setFocusMode(!focusMode)}
                className={`p-2 rounded-xl border transition-colors ${
                  focusMode
                    ? 'bg-purple-500/20 border-purple-500/50 text-purple-400'
                    : 'bg-navy-800 border-navy-600 text-gray-400 hover:text-white'
                }`}
                title={focusMode ? 'Exit Focus Mode (F)' : 'Focus Mode (F)'}
              >
                {focusMode ? <Eye className="w-4 h-4" /> : <EyeOff className="w-4 h-4" />}
              </button>

              {/* Search */}
              <div className="relative">
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-500" />
                <input
                  type="text"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Search tasks..."
                  className="pl-9 pr-4 py-2 w-64 bg-navy-800 border border-navy-600 rounded-xl text-white text-sm placeholder-gray-500 focus:outline-none focus:border-cyan-500"
                />
                {searchQuery && (
                  <button
                    onClick={() => setSearchQuery('')}
                    className="absolute right-3 top-1/2 -translate-y-1/2 text-gray-500 hover:text-white"
                  >
                    <X className="w-4 h-4" />
                  </button>
                )}
              </div>

              {/* Filter button */}
              <div className="relative">
                <button
                  onClick={() => setShowFilters(!showFilters)}
                  className={`flex items-center gap-2 px-3 py-2 rounded-xl border transition-colors ${
                    filterPriority !== 'all'
                      ? 'bg-cyan-500/20 border-cyan-500/50 text-cyan-400'
                      : 'bg-navy-800 border-navy-600 text-gray-400 hover:text-white'
                  }`}
                >
                  <Filter className="w-4 h-4" />
                  {filterPriority !== 'all' && (
                    <span className="text-sm capitalize">{filterPriority}</span>
                  )}
                </button>

                {/* Filter dropdown */}
                {showFilters && (
                  <div className="absolute right-0 top-full mt-2 z-20 bg-navy-800 border border-navy-600 rounded-xl shadow-xl py-2 min-w-[160px]">
                    <div className="px-4 py-2 text-xs font-medium text-gray-500 uppercase tracking-wider">
                      Priority
                    </div>
                    {(['all', 'high', 'medium', 'low'] as const).map((priority) => (
                      <button
                        key={priority}
                        onClick={() => {
                          setFilterPriority(priority);
                          setShowFilters(false);
                        }}
                        className={`w-full flex items-center gap-2 px-4 py-2 text-left text-sm ${
                          filterPriority === priority
                            ? 'text-cyan-400 bg-cyan-500/10'
                            : 'text-gray-300 hover:bg-navy-700'
                        }`}
                      >
                        {priority === 'all' ? (
                          'All priorities'
                        ) : (
                          <span
                            className={`px-2 py-0.5 rounded text-xs font-medium ${
                              priority === 'high'
                                ? 'bg-red-500/20 text-red-400'
                                : priority === 'medium'
                                ? 'bg-yellow-500/20 text-yellow-400'
                                : 'bg-blue-500/20 text-blue-400'
                            }`}
                          >
                            {priority}
                          </span>
                        )}
                      </button>
                    ))}
                  </div>
                )}
              </div>

              {/* Selection Mode Toggle */}
              <button
                onClick={() => {
                  if (isSelectionMode) {
                    clearSelection();
                  } else {
                    setIsSelectionMode(true);
                  }
                }}
                className={`p-2 rounded-xl border transition-colors ${
                  isSelectionMode
                    ? 'bg-orange-500/20 border-orange-500/50 text-orange-400'
                    : 'bg-navy-800 border-navy-600 text-gray-400 hover:text-white'
                }`}
                title={isSelectionMode ? 'Cancel Selection' : 'Select Multiple'}
              >
                <CheckSquare className="w-4 h-4" />
              </button>

              {activeView === 'my-tasks' && activeBucket !== 'done' && activeBucket !== 'inbox' && (
                <button
                  onClick={() => setIsAddingTask(true)}
                  className="flex items-center gap-2 px-4 py-2 bg-cyan-500 text-white rounded-xl hover:bg-cyan-400 transition-colors"
                >
                  <Plus className="w-5 h-5" />
                  Add Task
                </button>
              )}
            </div>
            </div>

            {/* Bulk Action Bar */}
            {isSelectionMode && (
              <div className="mb-4 flex items-center justify-between p-3 bg-orange-500/10 border border-orange-500/30 rounded-xl">
                <div className="flex items-center gap-4">
                  <span className="text-orange-400 font-medium">
                    {selectedTaskIds.size} selected
                  </span>
                  <button
                    type="button"
                    onClick={selectAllTasks}
                    className="text-sm text-gray-400 hover:text-white transition-colors"
                  >
                    Select All
                  </button>
                  <button
                    type="button"
                    onClick={clearSelection}
                    className="text-sm text-gray-400 hover:text-white transition-colors"
                  >
                    Clear
                  </button>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={handleBulkComplete}
                    disabled={selectedTaskIds.size === 0}
                    className="flex items-center gap-2 px-4 py-2 bg-green-500 text-white rounded-lg hover:bg-green-400 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
                  >
                    <Check className="w-4 h-4" />
                    Complete
                  </button>
                  <button
                    type="button"
                    onClick={handleBulkDelete}
                    disabled={selectedTaskIds.size === 0}
                    className="flex items-center gap-2 px-4 py-2 bg-red-500 text-white rounded-lg hover:bg-red-400 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
                  >
                    <Trash2 className="w-4 h-4" />
                    Delete
                  </button>
                </div>
              </div>
            )}

            {/* Quick Add Input */}
            {!isAddingTask && activeView === 'my-tasks' && activeBucket !== 'done' && activeBucket !== 'inbox' && (
              <div className="mb-4">
                <div className="relative">
                  <Zap className="absolute left-4 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-500" />
                  <input
                    type="text"
                    value={quickAddText}
                    onChange={(e) => setQuickAddText(e.target.value)}
                    onKeyDown={handleQuickAdd}
                    placeholder="Quick add task... (press Enter)"
                    className="w-full pl-11 pr-4 py-3 bg-navy-800/30 border border-navy-700 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:border-cyan-500 focus:bg-navy-800/50 transition-colors"
                  />
                  {quickAddText && (
                    <span className="absolute right-4 top-1/2 -translate-y-1/2 text-xs text-gray-500">
                      Press Enter to add
                    </span>
                  )}
                </div>
              </div>
            )}

            {/* Add task form */}
            {isAddingTask && (
              <form onSubmit={handleCreateTask} className="mb-6 bg-navy-800/50 border border-navy-600 rounded-xl p-4 space-y-4">
                {/* Task title */}
                <div className="flex gap-3">
                  <input
                    id="task-text"
                    name="task_text"
                    type="text"
                    value={newTaskText}
                    onChange={(e) => setNewTaskText(e.target.value)}
                    placeholder="What needs to be done?"
                    className="flex-1 bg-navy-900 border border-navy-600 rounded-xl px-4 py-3 text-white placeholder-gray-500 focus:outline-none focus:border-cyan-500 focus:ring-1 focus:ring-cyan-500"
                    autoFocus
                  />
                </div>

                {/* Description */}
                <div>
                  <textarea
                    id="task-description"
                    name="description"
                    value={newTaskDescription}
                    onChange={(e) => setNewTaskDescription(e.target.value)}
                    placeholder="Add description or notes (optional)"
                    rows={2}
                    className="w-full bg-navy-900 border border-navy-600 rounded-xl px-4 py-3 text-white placeholder-gray-500 focus:outline-none focus:border-cyan-500 focus:ring-1 focus:ring-cyan-500 resize-none"
                  />
                </div>

                {/* Row 1: Assignee & Priority */}
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label htmlFor="task-assignee" className="block text-sm text-gray-400 mb-1">Assign to</label>
                    <Select
                      value={newTaskAssignee?.toString() || '__none__'}
                      onValueChange={(val: string) => setNewTaskAssignee(val === '__none__' ? null : Number(val))}
                    >
                      <SelectTrigger className="w-full bg-navy-900 border border-navy-600 rounded-lg px-3 py-2 text-white text-sm focus:outline-none focus:border-cyan-500">
                        <SelectValue placeholder="No one (my task)" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="__none__">No one (my task)</SelectItem>
                        {teamMembers.map((member) => (
                          <SelectItem key={member.id} value={member.id.toString()}>
                            {member.full_name} {member.is_current_user ? '(me)' : ''}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                  <div>
                    <label htmlFor="task-priority" className="block text-sm text-gray-400 mb-1">Priority</label>
                    <Select
                      value={newTaskPriority || '__none__'}
                      onValueChange={(val: string) => setNewTaskPriority(val === '__none__' ? '' : val as 'low' | 'medium' | 'high')}
                    >
                      <SelectTrigger className="w-full bg-navy-900 border border-navy-600 rounded-lg px-3 py-2 text-white text-sm focus:outline-none focus:border-cyan-500">
                        <SelectValue placeholder="None" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="__none__">None</SelectItem>
                        <SelectItem value="low">Low</SelectItem>
                        <SelectItem value="medium">Medium</SelectItem>
                        <SelectItem value="high">High</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
                </div>

                {/* Row 2: Due Date & Bucket */}
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label htmlFor="task-due-date" className="block text-sm text-gray-400 mb-1">Due date</label>
                    <div className="flex gap-2">
                      <input
                        id="task-due-date"
                        name="due_date"
                        type="date"
                        value={newTaskDueDate}
                        onChange={(e) => setNewTaskDueDate(e.target.value)}
                        className="flex-1 bg-navy-900 border border-navy-600 rounded-lg px-3 py-2 text-white text-sm focus:outline-none focus:border-cyan-500"
                      />
                    </div>
                    {/* Quick date picks */}
                    <div className="flex gap-1 mt-2">
                      <button
                        type="button"
                        onClick={() => {
                          const today = new Date();
                          setNewTaskDueDate(today.toISOString().split('T')[0]);
                        }}
                        className={`px-2 py-1 text-xs rounded-md transition-colors ${
                          newTaskDueDate === new Date().toISOString().split('T')[0]
                            ? 'bg-cyan-500 text-white'
                            : 'bg-navy-700 text-gray-400 hover:bg-navy-600 hover:text-white'
                        }`}
                      >
                        Today
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          const tomorrow = new Date();
                          tomorrow.setDate(tomorrow.getDate() + 1);
                          setNewTaskDueDate(tomorrow.toISOString().split('T')[0]);
                        }}
                        className={`px-2 py-1 text-xs rounded-md transition-colors ${
                          (() => {
                            const tomorrow = new Date();
                            tomorrow.setDate(tomorrow.getDate() + 1);
                            return newTaskDueDate === tomorrow.toISOString().split('T')[0];
                          })()
                            ? 'bg-cyan-500 text-white'
                            : 'bg-navy-700 text-gray-400 hover:bg-navy-600 hover:text-white'
                        }`}
                      >
                        Tomorrow
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          const nextWeek = new Date();
                          nextWeek.setDate(nextWeek.getDate() + 7);
                          setNewTaskDueDate(nextWeek.toISOString().split('T')[0]);
                        }}
                        className="px-2 py-1 text-xs bg-navy-700 text-gray-400 rounded-md hover:bg-navy-600 hover:text-white transition-colors"
                      >
                        +1 Week
                      </button>
                      {newTaskDueDate && (
                        <button
                          type="button"
                          onClick={() => setNewTaskDueDate('')}
                          className="px-2 py-1 text-xs bg-red-500/20 text-red-400 rounded-md hover:bg-red-500/30 transition-colors"
                        >
                          Clear
                        </button>
                      )}
                    </div>
                  </div>
                  <div>
                    <label htmlFor="task-bucket" className="block text-sm text-gray-400 mb-1">Bucket</label>
                    <Select
                      value={newTaskBucket}
                      onValueChange={(val: string) => setNewTaskBucket(val as 'today' | 'upcoming' | 'someday')}
                    >
                      <SelectTrigger className="w-full bg-navy-900 border border-navy-600 rounded-lg px-3 py-2 text-white text-sm focus:outline-none focus:border-cyan-500">
                        <SelectValue placeholder="Today" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="today">Today</SelectItem>
                        <SelectItem value="upcoming">Upcoming</SelectItem>
                        <SelectItem value="someday">Someday</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
                </div>

                {/* Tags */}
                <div>
                  <label htmlFor="task-tags" className="block text-sm text-gray-400 mb-1">Tags (comma separated)</label>
                  <input
                    id="task-tags"
                    name="tags"
                    type="text"
                    value={newTaskTags}
                    onChange={(e) => setNewTaskTags(e.target.value)}
                    placeholder="e.g., urgent, client-work, follow-up"
                    className="w-full bg-navy-900 border border-navy-600 rounded-lg px-3 py-2 text-white text-sm placeholder-gray-500 focus:outline-none focus:border-cyan-500"
                  />
                </div>

                {/* Action buttons */}
                <div className="flex justify-end gap-3 pt-2 border-t border-navy-600">
                  <button
                    type="button"
                    onClick={resetNewTaskForm}
                    className="px-4 py-2 bg-navy-700 text-gray-300 rounded-lg hover:bg-navy-600 transition-colors"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={!newTaskText.trim()}
                    className="px-6 py-2 bg-cyan-500 text-white rounded-lg hover:bg-cyan-400 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
                  >
                    Create Task
                  </button>
                </div>
              </form>
            )}

            {/* Calendar View */}
            {showCalendar && (
              <div className="mb-6">
                <TaskCalendar
                  onClose={() => setShowCalendar(false)}
                  onTaskClick={(task) => {
                    // Navigate to the task's bucket
                    if (task.status === 'done') {
                      setActiveBucket('done');
                    } else {
                      setActiveBucket(task.bucket);
                    }
                    setActiveView('my-tasks');
                    setShowCalendar(false);
                  }}
                />
              </div>
            )}

            {/* Task list */}
            <div className="space-y-3">
              {activeView === 'assigned-to-me' ? (
                // Assigned to me view
                overview?.assigned_to_me.length === 0 ? (
                  <div className="text-center py-16">
                    <Users className="w-16 h-16 text-gray-600 mx-auto mb-4" />
                    <p className="text-gray-400 text-lg">No tasks assigned to you</p>
                    <p className="text-gray-500 text-sm mt-1">
                      When team members assign tasks to you, they'll appear here
                    </p>
                  </div>
                ) : (
                  overview?.assigned_to_me.map((task) => (
                    <TaskItem key={task.id} task={task} showCreator />
                  ))
                )
              ) : activeBucket === 'inbox' ? (
                // Inbox view
                getActiveTasks().length === 0 ? (
                  <div className="text-center py-16">
                    <Inbox className="w-16 h-16 text-gray-600 mx-auto mb-4" />
                    <p className="text-gray-400 text-lg">Inbox is empty</p>
                    <p className="text-gray-500 text-sm mt-1">
                      Tasks from AI or integrations will appear here
                    </p>
                  </div>
                ) : (
                  getActiveTasks().map((task) => <InboxTaskItem key={task.id} task={task} />)
                )
              ) : activeBucket === 'done' && isDoneCollapsed ? (
                // Done section collapsed - show summary
                <div className="text-center py-8">
                  <p className="text-gray-400">
                    {getActiveTasks().length} completed task{getActiveTasks().length !== 1 ? 's' : ''} hidden
                  </p>
                </div>
              ) : getActiveTasks().length === 0 ? (
                <div className="text-center py-16">
                  {getBucketIcon(activeBucket)}
                  <p className="text-gray-400 text-lg mt-4">
                    {activeBucket === 'done'
                      ? 'No completed tasks yet'
                      : `No tasks in ${getBucketLabel(activeBucket)}`}
                  </p>
                  {activeBucket !== 'done' && (
                    <button
                      onClick={() => setIsAddingTask(true)}
                      className="mt-4 text-cyan-400 hover:text-cyan-300 flex items-center gap-2 mx-auto"
                    >
                      <Plus className="w-4 h-4" />
                      Add your first task
                    </button>
                  )}
                </div>
              ) : (
                getActiveTasks().map((task) => (
                  <TaskItem key={task.id} task={task} showAssignee />
                ))
              )}
            </div>
          </div>
        </div>
      </main>

      {/* Click outside to close menus */}
      {(menuTaskId || assigningTaskId || showFilters) && (
        <div
          className="fixed inset-0 z-10"
          onClick={() => {
            setMenuTaskId(null);
            setAssigningTaskId(null);
            setShowFilters(false);
          }}
        />
      )}

      {/* Delete Confirmation Modal */}
      {deleteConfirmTaskId && (
        <div className="fixed inset-0 z-50 flex items-center justify-center">
          {/* Backdrop */}
          <div
            className="absolute inset-0 bg-black/60 backdrop-blur-sm"
            onClick={() => setDeleteConfirmTaskId(null)}
          />
          {/* Modal */}
          <div className="relative bg-navy-800 border border-navy-600 rounded-2xl shadow-2xl p-6 max-w-md w-full mx-4 animate-in fade-in zoom-in duration-200">
            <div className="flex items-start gap-4">
              <div className="p-3 rounded-full bg-red-500/20">
                <Trash2 className="w-6 h-6 text-red-400" />
              </div>
              <div className="flex-1">
                <h3 className="text-lg font-semibold text-white mb-2">Delete Task?</h3>
                <p className="text-gray-400 text-sm mb-1">
                  Are you sure you want to delete this task?
                </p>
                {taskToDelete && (
                  <p className="text-white font-medium text-sm bg-navy-900/50 rounded-lg px-3 py-2 mt-2">
                    "{taskToDelete.task_text}"
                  </p>
                )}
              </div>
            </div>
            <div className="flex justify-end gap-3 mt-6">
              <button
                onClick={() => setDeleteConfirmTaskId(null)}
                className="px-4 py-2 bg-navy-700 text-gray-300 rounded-lg hover:bg-navy-600 transition-colors"
              >
                Cancel
              </button>
              <button
                onClick={handleDeleteConfirm}
                className="px-4 py-2 bg-red-500 text-white rounded-lg hover:bg-red-400 transition-colors flex items-center gap-2"
              >
                <Trash2 className="w-4 h-4" />
                Delete
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Keyboard Shortcuts Help Modal */}
      {showKeyboardHelp && (
        <div className="fixed inset-0 z-50 flex items-center justify-center">
          <div
            className="absolute inset-0 bg-black/60 backdrop-blur-sm"
            onClick={() => setShowKeyboardHelp(false)}
          />
          <div className="relative bg-navy-800 border border-navy-600 rounded-2xl shadow-2xl p-6 max-w-md w-full mx-4">
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-lg font-semibold text-white flex items-center gap-2">
                <Keyboard className="w-5 h-5 text-cyan-400" />
                Keyboard Shortcuts
              </h3>
              <button
                onClick={() => setShowKeyboardHelp(false)}
                className="p-1 text-gray-400 hover:text-white"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="space-y-3">
              <div className="flex items-center justify-between py-2 border-b border-navy-700">
                <span className="text-gray-300">New task</span>
                <kbd className="px-2 py-1 bg-navy-700 rounded text-sm text-cyan-400 font-mono">N</kbd>
              </div>
              <div className="flex items-center justify-between py-2 border-b border-navy-700">
                <span className="text-gray-300">Focus mode</span>
                <kbd className="px-2 py-1 bg-navy-700 rounded text-sm text-cyan-400 font-mono">F</kbd>
              </div>
              <div className="flex items-center justify-between py-2 border-b border-navy-700">
                <span className="text-gray-300">Go to Today</span>
                <kbd className="px-2 py-1 bg-navy-700 rounded text-sm text-cyan-400 font-mono">1</kbd>
              </div>
              <div className="flex items-center justify-between py-2 border-b border-navy-700">
                <span className="text-gray-300">Go to Upcoming</span>
                <kbd className="px-2 py-1 bg-navy-700 rounded text-sm text-cyan-400 font-mono">2</kbd>
              </div>
              <div className="flex items-center justify-between py-2 border-b border-navy-700">
                <span className="text-gray-300">Go to Someday</span>
                <kbd className="px-2 py-1 bg-navy-700 rounded text-sm text-cyan-400 font-mono">3</kbd>
              </div>
              <div className="flex items-center justify-between py-2 border-b border-navy-700">
                <span className="text-gray-300">Show shortcuts</span>
                <kbd className="px-2 py-1 bg-navy-700 rounded text-sm text-cyan-400 font-mono">?</kbd>
              </div>
              <div className="flex items-center justify-between py-2">
                <span className="text-gray-300">Close / Cancel</span>
                <kbd className="px-2 py-1 bg-navy-700 rounded text-sm text-cyan-400 font-mono">Esc</kbd>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Meeting Detail Modal */}
      {meetingDetailTask && meetingDetailTask.description && (
        <div className="fixed inset-0 z-50 flex items-center justify-center">
          <div
            className="absolute inset-0 bg-black/60 backdrop-blur-sm"
            onClick={() => setMeetingDetailTask(null)}
          />
          <div className="relative bg-navy-800 border border-cyan-500/30 rounded-2xl shadow-2xl p-6 max-w-lg w-full mx-4 max-h-[80vh] overflow-y-auto">
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-lg font-semibold text-white flex items-center gap-2">
                <Zap className="w-5 h-5 text-cyan-400" />
                Meeting Details
              </h3>
              <button
                onClick={() => setMeetingDetailTask(null)}
                className="p-1 text-gray-400 hover:text-white"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="mb-4 p-3 bg-navy-700/50 rounded-lg">
              <p className="text-white font-medium">{meetingDetailTask.task_text}</p>
            </div>

            <div className="space-y-3 text-sm">
              {meetingDetailTask.description.split('\n').map((line: string, idx: number) => {
                // Parse markdown-style content
                if (line.startsWith('**') && line.includes(':**')) {
                  const [label, ...valueParts] = line.replace(/\*\*/g, '').split(':');
                  const value = valueParts.join(':').trim();

                  // Check for links
                  if (label === 'Links' && value.includes('[')) {
                    const links = value.match(/\[([^\]]+)\]\(([^)]+)\)/g) || [];
                    return (
                      <div key={idx} className="flex flex-col gap-2">
                        <span className="text-gray-400 font-medium">{label}</span>
                        <div className="flex flex-wrap gap-2">
                          {links.map((link: string, linkIdx: number) => {
                            const match = link.match(/\[([^\]]+)\]\(([^)]+)\)/);
                            if (match) {
                              return (
                                <a
                                  key={linkIdx}
                                  href={match[2]}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="flex items-center gap-1 px-3 py-1.5 bg-cyan-500/20 text-cyan-400 rounded-lg hover:bg-cyan-500/30 transition-colors"
                                >
                                  <ExternalLink className="w-3.5 h-3.5" />
                                  {match[1]}
                                </a>
                              );
                            }
                            return null;
                          })}
                        </div>
                      </div>
                    );
                  }

                  return (
                    <div key={idx} className="flex items-start gap-2">
                      <span className="text-gray-400 font-medium min-w-[100px]">{label}:</span>
                      <span className="text-white">{value}</span>
                    </div>
                  );
                }
                return null;
              })}
            </div>

            <div className="mt-6 flex justify-end">
              <button
                onClick={() => setMeetingDetailTask(null)}
                className="px-4 py-2 bg-navy-600 text-white rounded-lg hover:bg-navy-500 transition-colors"
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Toast Notification */}
      {toast && (
        <div className="fixed bottom-6 right-6 z-50 animate-in slide-in-from-bottom-5 fade-in duration-300">
          <div className={`px-4 py-3 rounded-lg shadow-lg border flex items-center gap-2 ${
            toast.type === 'success'
              ? 'bg-green-500/90 border-green-400 text-white'
              : toast.type === 'error'
              ? 'bg-red-500/90 border-red-400 text-white'
              : 'bg-cyan-500/90 border-cyan-400 text-white'
          }`}>
            {toast.type === 'success' && <Check className="w-4 h-4" />}
            {toast.type === 'error' && <AlertCircle className="w-4 h-4" />}
            {toast.type === 'info' && <Zap className="w-4 h-4" />}
            <span className="text-sm font-medium">{toast.message}</span>
          </div>
        </div>
      )}
    </div>
  );
};

export default Tasks;
