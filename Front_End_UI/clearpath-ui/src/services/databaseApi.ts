import { API_URL } from '../config'
import { authApi } from './authApi'
import { apiFetch } from './apiFetch'

export interface TableInfo {
  name: string
  display_name: string
  row_count: number
  description: string
}

export interface TableDataResponse {
  table_name: string
  total_rows: number
  filtered_rows: number
  data: Record<string, any>[]
  columns: string[]
}

export interface DatabaseApiOptions {
  search?: string
  date_range?: 'all' | 'today' | '7days' | '30days' | '90days'
  start_date?: string
  end_date?: string
  sort_by?: string
  sort_order?: 'asc' | 'desc'
  limit?: number
  offset?: number
}

class DatabaseApiService {
  private baseUrl: string

  constructor() {
    this.baseUrl = API_URL
  }

  /**
   * Get auth headers with JWT token from localStorage
   */
  private getAuthHeaders(): HeadersInit {
    const token = authApi.getToken()
    if (!token) {
      throw new Error('Not authenticated')
    }
    return {
      'Authorization': `Bearer ${token}`,
      'Content-Type': 'application/json',
    }
  }

  /**
   * Get list of all available tables
   */
  async getTables(): Promise<TableInfo[]> {
    try {
      const response = await apiFetch(`${this.baseUrl}/database/tables`, {
        method: 'GET',
        headers: this.getAuthHeaders(),
      })

      if (!response.ok) {
        throw new Error(`Failed to fetch tables: ${response.statusText}`)
      }

      return await response.json()
    } catch (error) {
      console.error('Error fetching tables:', error)
      throw error
    }
  }

  /**
   * Get data from a specific table
   */
  async getTableData(
    tableName: string,
    options: DatabaseApiOptions = {}
  ): Promise<TableDataResponse> {
    try {
      const params = new URLSearchParams()

      if (options.search) {
        params.append('search', options.search)
      }

      if (options.date_range && options.date_range !== 'all') {
        params.append('date_range', options.date_range)
      }

      if (options.start_date) {
        params.append('start_date', options.start_date)
      }

      if (options.end_date) {
        params.append('end_date', options.end_date)
      }

      if (options.sort_by) {
        params.append('sort_by', options.sort_by)
      }

      if (options.sort_order) {
        params.append('sort_order', options.sort_order)
      }

      if (options.limit) {
        params.append('limit', options.limit.toString())
      }

      if (options.offset) {
        params.append('offset', options.offset.toString())
      }

      const url = `${this.baseUrl}/database/tables/${tableName}${params.toString() ? '?' + params.toString() : ''}`

      const response = await apiFetch(url, {
        method: 'GET',
        headers: this.getAuthHeaders(),
      })

      if (!response.ok) {
        throw new Error(`Failed to fetch table data: ${response.statusText}`)
      }

      return await response.json()
    } catch (error) {
      console.error(`Error fetching data from table ${tableName}:`, error)
      throw error
    }
  }

  /**
   * Get detailed information for a specific row
   */
  async getRowDetails(
    tableName: string,
    rowId: number
  ): Promise<Record<string, any>> {
    try {
      const response = await apiFetch(
        `${this.baseUrl}/database/tables/${tableName}/row/${rowId}`,
        {
          method: 'GET',
          headers: this.getAuthHeaders(),
        }
      )

      if (!response.ok) {
        throw new Error(`Failed to fetch row details: ${response.statusText}`)
      }

      return await response.json()
    } catch (error) {
      console.error(`Error fetching row ${rowId} from table ${tableName}:`, error)
      throw error
    }
  }

  /**
   * Check database connection health
   */
  async checkHealth(): Promise<{ status: string; database: string }> {
    try {
      const response = await apiFetch(`${this.baseUrl}/database/health`, {
        method: 'GET',
        headers: {
          'Content-Type': 'application/json',
        },
      })

      if (!response.ok) {
        throw new Error(`Health check failed: ${response.statusText}`)
      }

      return await response.json()
    } catch (error) {
      console.error('Database health check error:', error)
      throw error
    }
  }

  /**
   * Export table data as CSV (client-side - for current page only)
   */
  exportToCSV(data: Record<string, any>[], filename: string): void {
    if (!data || data.length === 0) {
      console.warn('No data to export')
      return
    }

    // Get headers from first row
    const headers = Object.keys(data[0])

    // Create CSV content
    const csvRows = [
      headers.join(','), // Header row
      ...data.map(row =>
        headers.map(header => {
          const value = row[header]
          // Escape values that contain commas or quotes
          if (typeof value === 'string' && (value.includes(',') || value.includes('"'))) {
            return `"${value.replace(/"/g, '""')}"`
          }
          return value
        }).join(',')
      )
    ]

    const csvContent = csvRows.join('\n')

    // Create blob and download
    const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' })
    const url = window.URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `${filename}.csv`
    link.click()
    window.URL.revokeObjectURL(url)
  }

  /**
   * Export full table data as CSV (server-side - exports all rows with filters)
   */
  async exportTableToCSV(
    tableName: string,
    options: DatabaseApiOptions = {}
  ): Promise<void> {
    try {
      const params = new URLSearchParams()

      if (options.search) {
        params.append('search', options.search)
      }

      if (options.date_range && options.date_range !== 'all') {
        params.append('date_range', options.date_range)
      }

      if (options.start_date) {
        params.append('start_date', options.start_date)
      }

      if (options.end_date) {
        params.append('end_date', options.end_date)
      }

      if (options.sort_by) {
        params.append('sort_by', options.sort_by)
      }

      if (options.sort_order) {
        params.append('sort_order', options.sort_order)
      }

      const url = `${this.baseUrl}/database/tables/${tableName}/export${params.toString() ? '?' + params.toString() : ''}`

      const token = authApi.getToken()
      if (!token) {
        throw new Error('Not authenticated')
      }

      const response = await apiFetch(url, {
        method: 'GET',
        headers: {
          'Authorization': `Bearer ${token}`,
        },
      })

      if (!response.ok) {
        throw new Error(`Failed to export table: ${response.statusText}`)
      }

      // Get the blob from response
      const blob = await response.blob()

      // Extract filename from Content-Disposition header or use default
      const contentDisposition = response.headers.get('Content-Disposition')
      let filename = `${tableName}_export.csv`

      if (contentDisposition) {
        const filenameMatch = contentDisposition.match(/filename="?(.+)"?/)
        if (filenameMatch && filenameMatch[1]) {
          filename = filenameMatch[1]
        }
      }

      // Create download link
      const downloadUrl = window.URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = downloadUrl
      link.download = filename
      link.click()
      window.URL.revokeObjectURL(downloadUrl)

      console.log(`Successfully exported ${tableName} to ${filename}`)
    } catch (error) {
      console.error(`Error exporting table ${tableName}:`, error)
      throw error
    }
  }
}

export const databaseApi = new DatabaseApiService()
