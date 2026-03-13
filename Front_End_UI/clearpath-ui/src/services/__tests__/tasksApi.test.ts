import { describe, it, expect, vi, beforeEach } from 'vitest'
import axios from 'axios'
import { tasksApi } from '../tasksApi'

// Mock axios entirely
vi.mock('axios')
const mockedAxios = vi.mocked(axios, true)

const mockTask = {
  id: 1,
  task_text: 'Test task',
  description: null,
  status: 'inbox' as const,
  bucket: 'today' as const,
  priority: 'medium' as const,
  due_date: null,
  created_at: new Date().toISOString(),
  updated_at: null,
  completed_at: null,
  source: 'manual',
  source_id: null,
  source_context: null,
  confidence_score: null,
  assignee_id: null,
  assignee_name: null,
  creator_id: 1,
  creator_name: 'Test Admin',
  is_recurring: false,
  recurrence_rule: null,
  tags: [],
}

describe('tasksApi', () => {
  beforeEach(() => {
    localStorage.clear()
    localStorage.setItem('auth_token', 'test-token')
    vi.clearAllMocks()
  })

  // -------------------------------------------------------------------------
  // createTask
  // -------------------------------------------------------------------------
  describe('createTask', () => {
    it('posts to /tasks and returns created task', async () => {
      mockedAxios.post = vi.fn().mockResolvedValueOnce({ data: mockTask })

      const result = await tasksApi.createTask({ task_text: 'Test task', bucket: 'today' })

      expect(mockedAxios.post).toHaveBeenCalledWith(
        expect.stringContaining('/tasks'),
        expect.objectContaining({ task_text: 'Test task' }),
        expect.any(Object)
      )
      expect(result.task_text).toBe('Test task')
      expect(result.id).toBe(1)
    })

    it('includes auth token in headers', async () => {
      mockedAxios.post = vi.fn().mockResolvedValueOnce({ data: mockTask })

      await tasksApi.createTask({ task_text: 'Task' })

      const config = (mockedAxios.post as any).mock.calls[0][2]
      expect(config.headers?.Authorization).toBe('Bearer test-token')
    })
  })

  // -------------------------------------------------------------------------
  // getTasks
  // -------------------------------------------------------------------------
  describe('getTasks', () => {
    it('calls GET /tasks', async () => {
      mockedAxios.get = vi.fn().mockResolvedValueOnce({ data: [mockTask] })

      const result = await tasksApi.getTasks()

      expect(mockedAxios.get).toHaveBeenCalledWith(
        expect.stringContaining('/tasks'),
        expect.any(Object)
      )
      expect(result).toHaveLength(1)
    })

    it('passes filter params', async () => {
      mockedAxios.get = vi.fn().mockResolvedValueOnce({ data: [] })

      await tasksApi.getTasks({ status: 'active', bucket: 'today' })

      const config = (mockedAxios.get as any).mock.calls[0][1]
      expect(config.params?.status).toBe('active')
      expect(config.params?.bucket).toBe('today')
    })
  })

  // -------------------------------------------------------------------------
  // getStats
  // -------------------------------------------------------------------------
  describe('getStats', () => {
    it('calls GET /tasks/stats', async () => {
      const mockStats = {
        total_tasks: 10, inbox_count: 3, active_count: 4, done_count: 3,
        today_count: 2, upcoming_count: 2, someday_count: 0,
        overdue_count: 1, completed_today: 1, completed_this_week: 3,
      }
      mockedAxios.get = vi.fn().mockResolvedValueOnce({ data: mockStats })

      const result = await tasksApi.getStats()

      expect(mockedAxios.get).toHaveBeenCalledWith(
        expect.stringContaining('/tasks/stats'),
        expect.any(Object)
      )
      expect(result.total_tasks).toBe(10)
      expect(result.overdue_count).toBe(1)
    })
  })

  // -------------------------------------------------------------------------
  // updateTask
  // -------------------------------------------------------------------------
  describe('updateTask', () => {
    it('sends PUT to /tasks/:id with update data', async () => {
      const updated = { ...mockTask, task_text: 'Updated task', status: 'active' as const }
      mockedAxios.put = vi.fn().mockResolvedValueOnce({ data: updated })

      const result = await tasksApi.updateTask(1, { task_text: 'Updated task', status: 'active' })

      expect(mockedAxios.put).toHaveBeenCalledWith(
        expect.stringContaining('/tasks/1'),
        expect.objectContaining({ task_text: 'Updated task' }),
        expect.any(Object)
      )
      expect(result.task_text).toBe('Updated task')
    })
  })

  // -------------------------------------------------------------------------
  // completeTask
  // -------------------------------------------------------------------------
  describe('completeTask', () => {
    it('posts to /tasks/:id/complete', async () => {
      const completed = { ...mockTask, status: 'done' as const, completed_at: new Date().toISOString() }
      mockedAxios.post = vi.fn().mockResolvedValueOnce({ data: completed })

      const result = await tasksApi.completeTask(1)

      expect(mockedAxios.post).toHaveBeenCalledWith(
        expect.stringContaining('/tasks/1/complete'),
        expect.any(Object),
        expect.any(Object)
      )
      expect(result.status).toBe('done')
    })
  })

  // -------------------------------------------------------------------------
  // deleteTask
  // -------------------------------------------------------------------------
  describe('deleteTask', () => {
    it('calls DELETE /tasks/:id', async () => {
      mockedAxios.delete = vi.fn().mockResolvedValueOnce({ data: {} })

      await tasksApi.deleteTask(1)

      expect(mockedAxios.delete).toHaveBeenCalledWith(
        expect.stringContaining('/tasks/1'),
        expect.any(Object)
      )
    })

    it('passes permanent=true when specified', async () => {
      mockedAxios.delete = vi.fn().mockResolvedValueOnce({ data: {} })

      await tasksApi.deleteTask(1, true)

      const config = (mockedAxios.delete as any).mock.calls[0][1]
      expect(config.params?.permanent).toBe(true)
    })
  })

  // -------------------------------------------------------------------------
  // getTasksByBucket
  // -------------------------------------------------------------------------
  describe('getTasksByBucket', () => {
    it('calls GET /tasks/by-bucket', async () => {
      const mockBuckets = { inbox: [], today: [mockTask], upcoming: [], someday: [], done: [] }
      mockedAxios.get = vi.fn().mockResolvedValueOnce({ data: mockBuckets })

      const result = await tasksApi.getTasksByBucket()

      expect(mockedAxios.get).toHaveBeenCalledWith(
        expect.stringContaining('/tasks/by-bucket'),
        expect.any(Object)
      )
      expect(result.today).toHaveLength(1)
    })
  })

  // -------------------------------------------------------------------------
  // getTeamMembers
  // -------------------------------------------------------------------------
  describe('getTeamMembers', () => {
    it('calls GET /tasks/team-members', async () => {
      const mockMembers = [
        { id: 1, email: 'admin@test.com', full_name: 'Admin', is_current_user: true }
      ]
      mockedAxios.get = vi.fn().mockResolvedValueOnce({ data: mockMembers })

      const result = await tasksApi.getTeamMembers()

      expect(mockedAxios.get).toHaveBeenCalledWith(
        expect.stringContaining('/tasks/team-members'),
        expect.any(Object)
      )
      expect(result[0].is_current_user).toBe(true)
    })
  })
})
