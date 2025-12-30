/**
 * Tasks API Service
 * Handles all task management operations
 */
import axios from 'axios';
import { API_URL } from '../config';

// Types
export interface Task {
  id: number;
  task_text: string;
  description?: string | null;
  status: 'inbox' | 'active' | 'done';
  bucket: 'today' | 'upcoming' | 'someday';
  priority?: 'low' | 'medium' | 'high' | null;
  due_date?: string | null;
  created_at: string;
  updated_at?: string | null;
  completed_at?: string | null;
  source: string;
  source_id?: string | null;
  source_context?: string | null;
  confidence_score?: number | null;
  assignee_id?: number | null;
  assignee_name?: string | null;
  creator_id: number;
  creator_name?: string | null;
  is_recurring: boolean;
  recurrence_rule?: string | null;
  tags: string[];
}

export interface TaskCreate {
  task_text: string;
  description?: string;
  status?: 'inbox' | 'active' | 'done';
  bucket?: 'today' | 'upcoming' | 'someday';
  priority?: 'low' | 'medium' | 'high';
  due_date?: string;
  tags?: string[];
  assignee_id?: number;
}

export interface TaskUpdate {
  task_text?: string;
  description?: string;
  status?: 'inbox' | 'active' | 'done';
  bucket?: 'today' | 'upcoming' | 'someday';
  priority?: 'low' | 'medium' | 'high' | '';
  due_date?: string;
  tags?: string[];
  assignee_id?: number;
}

export interface TaskStats {
  total_tasks: number;
  inbox_count: number;
  active_count: number;
  done_count: number;
  today_count: number;
  upcoming_count: number;
  someday_count: number;
  overdue_count: number;
  completed_today: number;
  completed_this_week: number;
}

export interface TasksByBucket {
  inbox: Task[];
  today: Task[];
  upcoming: Task[];
  someday: Task[];
  done: Task[];
}

export interface TagInfo {
  name: string;
  count: number;
}

export interface TeamMember {
  id: number;
  email: string;
  full_name: string;
  is_current_user: boolean;
}

export interface TasksOverview {
  my_tasks: TasksByBucket;
  assigned_to_me: Task[];
  assigned_done: Task[];
  stats: {
    my_total_active: number;
    my_today_count: number;
    my_upcoming_count: number;
    my_someday_count: number;
    inbox_count: number;
    assigned_to_me_count: number;
    my_completed_today: number;
    my_overdue: number;
    assigned_overdue: number;
  };
}

export interface DateSummary {
  total: number;
  pending: number;
  completed: number;
  has_high_priority: boolean;
  is_overdue: boolean;
}

export interface CalendarData {
  year: number;
  month: number;
  tasks_by_date: Record<string, Task[]>;
  date_summary: Record<string, DateSummary>;
}

// Helper to get auth headers
const getAuthHeaders = () => {
  const token = localStorage.getItem('auth_token');
  return {
    Authorization: `Bearer ${token}`,
    'Content-Type': 'application/json',
  };
};

// API Functions
export const tasksApi = {
  // Create a new task
  async createTask(data: TaskCreate): Promise<Task> {
    const response = await axios.post(`${API_URL}/tasks`, data, {
      headers: getAuthHeaders(),
    });
    return response.data;
  },

  // Get all tasks with optional filters
  async getTasks(params?: {
    status?: string;
    bucket?: string;
    priority?: string;
    tag?: string;
    search?: string;
    include_done?: boolean;
    limit?: number;
    offset?: number;
  }): Promise<Task[]> {
    const response = await axios.get(`${API_URL}/tasks`, {
      headers: getAuthHeaders(),
      params,
    });
    return response.data;
  },

  // Get tasks organized by bucket (main view)
  async getTasksByBucket(): Promise<TasksByBucket> {
    const response = await axios.get(`${API_URL}/tasks/by-bucket`, {
      headers: getAuthHeaders(),
    });
    return response.data;
  },

  // Get task statistics
  async getStats(): Promise<TaskStats> {
    const response = await axios.get(`${API_URL}/tasks/stats`, {
      headers: getAuthHeaders(),
    });
    return response.data;
  },

  // Get a single task
  async getTask(taskId: number): Promise<Task> {
    const response = await axios.get(`${API_URL}/tasks/${taskId}`, {
      headers: getAuthHeaders(),
    });
    return response.data;
  },

  // Update a task
  async updateTask(taskId: number, data: TaskUpdate): Promise<Task> {
    const response = await axios.put(`${API_URL}/tasks/${taskId}`, data, {
      headers: getAuthHeaders(),
    });
    return response.data;
  },

  // Complete a task
  async completeTask(taskId: number): Promise<Task> {
    const response = await axios.post(`${API_URL}/tasks/${taskId}/complete`, {}, {
      headers: getAuthHeaders(),
    });
    return response.data;
  },

  // Uncomplete a task (undo)
  async uncompleteTask(taskId: number): Promise<Task> {
    const response = await axios.post(`${API_URL}/tasks/${taskId}/uncomplete`, {}, {
      headers: getAuthHeaders(),
    });
    return response.data;
  },

  // Activate a task (move from inbox to active)
  async activateTask(taskId: number, bucket: 'today' | 'upcoming' | 'someday' = 'today'): Promise<Task> {
    const response = await axios.post(`${API_URL}/tasks/${taskId}/activate`, {}, {
      headers: getAuthHeaders(),
      params: { bucket },
    });
    return response.data;
  },

  // Move task to a different bucket
  async moveTask(taskId: number, bucket: 'today' | 'upcoming' | 'someday'): Promise<Task> {
    const response = await axios.post(`${API_URL}/tasks/${taskId}/move`, {}, {
      headers: getAuthHeaders(),
      params: { bucket },
    });
    return response.data;
  },

  // Delete a task
  async deleteTask(taskId: number, permanent: boolean = false): Promise<void> {
    await axios.delete(`${API_URL}/tasks/${taskId}`, {
      headers: getAuthHeaders(),
      params: { permanent },
    });
  },

  // Bulk actions
  async bulkAction(
    taskIds: number[],
    action: 'complete' | 'delete' | 'move_to_today' | 'move_to_upcoming' | 'move_to_someday' | 'activate'
  ): Promise<{ message: string; action: string }> {
    const response = await axios.post(`${API_URL}/tasks/bulk-action`, {
      task_ids: taskIds,
      action,
    }, {
      headers: getAuthHeaders(),
    });
    return response.data;
  },

  // Get all tags
  async getAllTags(): Promise<TagInfo[]> {
    const response = await axios.get(`${API_URL}/tasks/tags/all`, {
      headers: getAuthHeaders(),
    });
    return response.data;
  },

  // Get tasks assigned to me (by others)
  async getAssignedToMe(includeDone: boolean = false): Promise<Task[]> {
    const response = await axios.get(`${API_URL}/tasks/assigned-to-me`, {
      headers: getAuthHeaders(),
      params: { include_done: includeDone },
    });
    return response.data;
  },

  // Get tasks I created
  async getMyCreated(includeDone: boolean = false): Promise<Task[]> {
    const response = await axios.get(`${API_URL}/tasks/my-created`, {
      headers: getAuthHeaders(),
      params: { include_done: includeDone },
    });
    return response.data;
  },

  // Get team members for assignment
  async getTeamMembers(): Promise<TeamMember[]> {
    const response = await axios.get(`${API_URL}/tasks/team-members`, {
      headers: getAuthHeaders(),
    });
    return response.data;
  },

  // Get full overview with assigned tasks
  async getOverview(): Promise<TasksOverview> {
    const response = await axios.get(`${API_URL}/tasks/overview`, {
      headers: getAuthHeaders(),
    });
    return response.data;
  },

  // Get calendar data for a month
  async getCalendarTasks(year: number, month: number): Promise<CalendarData> {
    const response = await axios.get(`${API_URL}/tasks/calendar`, {
      headers: getAuthHeaders(),
      params: { year, month },
    });
    return response.data;
  },

  // Get tasks for a specific day
  async getDayTasks(dateStr: string): Promise<Task[]> {
    const response = await axios.get(`${API_URL}/tasks/calendar/day`, {
      headers: getAuthHeaders(),
      params: { date_str: dateStr },
    });
    return response.data;
  },

  // ===== Fireflies.ai Integration =====

  // Get recent meeting transcripts from Fireflies
  async getFirefliesTranscripts(limit: number = 10, skip: number = 0): Promise<any> {
    const response = await axios.get(`${API_URL}/tasks/fireflies/transcripts`, {
      headers: getAuthHeaders(),
      params: { limit, skip },
    });
    return response.data;
  },

  // Get a specific transcript by ID
  async getFirefliesTranscript(transcriptId: string): Promise<any> {
    const response = await axios.get(`${API_URL}/tasks/fireflies/transcripts/${transcriptId}`, {
      headers: getAuthHeaders(),
    });
    return response.data;
  },

  // Get action items from a transcript
  async getTranscriptActionItems(transcriptId: string): Promise<{ action_items: any[]; count: number }> {
    const response = await axios.get(`${API_URL}/tasks/fireflies/transcripts/${transcriptId}/action-items`, {
      headers: getAuthHeaders(),
    });
    return response.data;
  },

  // Import tasks from a Fireflies transcript with optional assignments
  async importTasksFromTranscript(
    transcriptId: string,
    taskAssignments?: Record<string, number>
  ): Promise<{ message: string; task_ids: number[]; transcript_id: string }> {
    const response = await axios.post(
      `${API_URL}/tasks/fireflies/transcripts/${transcriptId}/import-tasks`,
      taskAssignments ? { task_assignments: taskAssignments } : {},
      {
        headers: getAuthHeaders(),
      }
    );
    return response.data;
  },

  // Get suggested task assignments based on names mentioned in action items
  async getSuggestedAssignments(transcriptId: string): Promise<{
    action_items_with_suggestions: Array<{
      index: number;
      text: string;
      suggested_assignee: { id: number; email: string; full_name: string } | null;
    }>;
    count: number;
  }> {
    const response = await axios.get(
      `${API_URL}/tasks/fireflies/transcripts/${transcriptId}/suggest-assignments`,
      {
        headers: getAuthHeaders(),
      }
    );
    return response.data;
  },

  // Get recent meetings with action item counts
  async getRecentMeetings(days: number = 7): Promise<{ meetings: any[]; count: number; days: number }> {
    const response = await axios.get(`${API_URL}/tasks/fireflies/recent-meetings`, {
      headers: getAuthHeaders(),
      params: { days },
    });
    return response.data;
  },

  // Sync Fireflies transcripts for current user
  async syncFireflies(): Promise<{ message: string; new_tasks: number; user_email: string }> {
    const response = await axios.post(`${API_URL}/tasks/fireflies/sync`, {}, {
      headers: getAuthHeaders(),
    });
    return response.data;
  },
};

export default tasksApi;
