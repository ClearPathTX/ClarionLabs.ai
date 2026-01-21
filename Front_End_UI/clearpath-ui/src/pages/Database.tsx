import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { Download, ChevronRight, Calendar, Database as DatabaseIcon, AlertCircle, ArrowUpDown, ArrowUp, ArrowDown } from 'lucide-react'
import { Button } from '../components/ui/Button'
import { Input } from '../components/ui/Input'
import { ProfileButton } from '../components/ProfileButton'
import { databaseApi } from '../services/databaseApi'
import { authApi } from '../services/authApi'
import type { TableInfo, TableDataResponse } from '../services/databaseApi'

export const Database = () => {
  const navigate = useNavigate()
  const [tables, setTables] = useState<TableInfo[]>([])
  const [selectedTable, setSelectedTable] = useState<string>('')
  const [tableData, setTableData] = useState<TableDataResponse | null>(null)
  const [searchQuery, setSearchQuery] = useState('')
  const [selectedRow, setSelectedRow] = useState<any>(null)
  const [dateRange, setDateRange] = useState<string>('all')
  const [customStartDate, setCustomStartDate] = useState<string>('')
  const [customEndDate, setCustomEndDate] = useState<string>('')
  const [sortBy, setSortBy] = useState<string | null>(null)
  const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('desc')
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [currentPage, setCurrentPage] = useState(0)
  const pageSize = 50

  // Check authentication on mount
  useEffect(() => {
    if (!authApi.isAuthenticated()) {
      console.warn('User not authenticated, redirecting to login...')
      navigate('/login')
      return
    }
    loadTables()
  }, [])

  // Load table data when selection changes
  useEffect(() => {
    if (selectedTable) {
      loadTableData()
    }
  }, [selectedTable, dateRange, customStartDate, customEndDate, currentPage, sortBy, sortOrder])

  // Load table data when search changes (with debounce)
  useEffect(() => {
    if (!selectedTable) return

    const timer = setTimeout(() => {
      setCurrentPage(0) // Reset to first page on search
      loadTableData()
    }, 500)

    return () => clearTimeout(timer)
  }, [searchQuery])

  const loadTables = async () => {
    setIsLoading(true)
    setError(null)

    try {
      const fetchedTables = await databaseApi.getTables()
      setTables(fetchedTables)

      // Select first table by default
      if (fetchedTables.length > 0 && !selectedTable) {
        setSelectedTable(fetchedTables[0].name)
      }
    } catch (err: any) {
      console.error('Error loading tables:', err)

      // Check if it's an authentication error
      if (err.message === 'Not authenticated') {
        navigate('/login')
        return
      }

      setError(err.message || 'Failed to load tables. Please check your connection.')
    } finally {
      setIsLoading(false)
    }
  }

  const loadTableData = async () => {
    if (!selectedTable) return

    setIsLoading(true)
    setError(null)

    try {
      const data = await databaseApi.getTableData(selectedTable, {
        search: searchQuery || undefined,
        date_range: (customStartDate || customEndDate) ? undefined : (dateRange as any),
        start_date: customStartDate || undefined,
        end_date: customEndDate || undefined,
        sort_by: sortBy || undefined,
        sort_order: sortOrder,
        limit: pageSize,
        offset: currentPage * pageSize,
      })
      setTableData(data)
    } catch (err) {
      console.error('Error loading table data:', err)
      setError(`Failed to load data from ${selectedTable}`)
    } finally {
      setIsLoading(false)
    }
  }

  const handleExport = async () => {
    if (!selectedTable) return

    try {
      setIsLoading(true)
      // Use server-side export to get all rows
      await databaseApi.exportTableToCSV(selectedTable, {
        search: searchQuery || undefined,
        date_range: (customStartDate || customEndDate) ? undefined : (dateRange as any),
        start_date: customStartDate || undefined,
        end_date: customEndDate || undefined,
        sort_by: sortBy || undefined,
        sort_order: sortOrder,
      })
    } catch (err) {
      console.error('Export failed:', err)
      setError('Failed to export data')
    } finally {
      setIsLoading(false)
    }
  }

  const handleColumnSort = (column: string) => {
    if (sortBy === column) {
      // Toggle sort order if same column
      setSortOrder(sortOrder === 'asc' ? 'desc' : 'asc')
    } else {
      // New column, default to descending
      setSortBy(column)
      setSortOrder('desc')
    }
    setCurrentPage(0) // Reset to first page on sort
  }

  const handleRowClick = async (row: any) => {
    setSelectedRow(row)

    // Optionally fetch full row details from API if needed
    // This is useful for large text fields that might be truncated
    // const rowId = row.id || row.call_id
    // if (rowId) {
    //   const details = await databaseApi.getRowDetails(selectedTable, rowId)
    //   setSelectedRow(details)
    // }
  }

  const totalPages = tableData ? Math.ceil(tableData.filtered_rows / pageSize) : 0

  return (
    <div className="min-h-screen flex hexagon-bg">
      {/* Sidebar */}
      <aside className="w-64 bg-surface border-r border-navy-500/30 p-4 overflow-y-auto">
        <h3 className="text-xs font-semibold text-gray-400 uppercase mb-3 tracking-wider flex items-center gap-2">
          <DatabaseIcon className="w-4 h-4" />
          AWS RDS Tables
        </h3>

        {isLoading && tables.length === 0 ? (
          <div className="text-sm text-gray-400">Loading tables...</div>
        ) : error && tables.length === 0 ? (
          <div className="text-sm text-red-400">{error}</div>
        ) : (
          <div className="space-y-1">
            {tables.map((table) => (
              <button
                key={table.name}
                onClick={() => {
                  setSelectedTable(table.name)
                  setSelectedRow(null)
                  setCurrentPage(0)
                }}
                className={`w-full text-left px-3 py-2 text-sm rounded-brand transition-base ${
                  selectedTable === table.name
                    ? 'bg-gradient-to-r from-primary-500 to-cyan-500 text-white shadow-glow'
                    : 'text-gray-400 hover:bg-surface-light hover:text-white'
                }`}
                title={table.description}
              >
                <div className="flex flex-col gap-1">
                  <div className="flex items-center justify-between">
                    <span className="font-medium">{table.display_name}</span>
                    <span className="text-xs opacity-75">{table.row_count.toLocaleString()}</span>
                  </div>
                  {selectedTable === table.name && (
                    <div className="text-xs opacity-75 line-clamp-2">{table.description}</div>
                  )}
                </div>
              </button>
            ))}
          </div>
        )}
      </aside>

      {/* Main Content */}
      <main className="flex-1 overflow-auto flex flex-col">
        {/* Header */}
        <header className="bg-gradient-to-r from-navy-900/95 via-navy-800/95 to-navy-900/95 backdrop-blur-xl border-b border-cyan-500/20 px-6 py-4 flex-shrink-0 relative shadow-lg shadow-cyan-500/5">
          <div className="absolute top-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-cyan-500/30 to-transparent"></div>

          <div className="max-w-full flex items-center justify-between">
            <div className="flex items-center gap-4">
              <div
                className="relative group cursor-pointer"
                onClick={() => navigate('/home')}
              >
                <div className="absolute -inset-1 bg-gradient-to-r from-cyan-500 to-blue-600 rounded-xl opacity-30 group-hover:opacity-50 blur transition duration-300"></div>
                <img src="/clearpath-logo.png" alt="ClarionLabs.AI Logo" className="relative h-11 w-11 object-contain" />
              </div>
              <div className="flex flex-col">
                <h1 className="text-2xl font-bold bg-gradient-to-r from-white via-cyan-100 to-blue-100 bg-clip-text text-transparent">
                  Database Explorer
                </h1>
                <p className="text-xs text-cyan-500/70 font-medium">
                  AWS RDS PostgreSQL • {selectedTable && tableData ? `${tableData.total_rows.toLocaleString()} rows` : 'Select a table'}
                </p>
              </div>
            </div>
            <ProfileButton />
          </div>

          <div className="absolute bottom-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-cyan-500/20 to-transparent"></div>
        </header>

        <div className="flex-1 overflow-auto p-6">
          <div className="max-w-full">

          {/* Toolbar */}
          <div className="bg-surface rounded-brand-lg p-4 mb-4 border border-navy-500/30">
            <div className="flex flex-col md:flex-row items-start md:items-center gap-4">
              <div className="flex-1 w-full md:w-auto">
                <Input
                  placeholder="Search table..."
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  className="w-full"
                  disabled={!selectedTable}
                />
              </div>

              {/* Date Range Picker */}
              <div className="flex items-center gap-2">
                <Calendar className="w-4 h-4 text-cyan-500" />
                <select
                  value={dateRange}
                  onChange={(e) => {
                    setDateRange(e.target.value)
                    if (e.target.value !== 'custom') {
                      setCustomStartDate('')
                      setCustomEndDate('')
                    }
                    setCurrentPage(0)
                  }}
                  className="px-4 py-2 bg-background border border-navy-500/50 text-white rounded-brand focus-ring text-sm"
                  disabled={!selectedTable}
                >
                  <option value="all">All Time</option>
                  <option value="today">Today</option>
                  <option value="7days">Last 7 Days</option>
                  <option value="30days">Last 30 Days</option>
                  <option value="90days">Last 90 Days</option>
                  <option value="custom">Custom Range</option>
                </select>
              </div>

              {/* Custom Date Range Inputs */}
              {dateRange === 'custom' && (
                <div className="flex items-center gap-2">
                  <input
                    type="date"
                    value={customStartDate}
                    onChange={(e) => {
                      setCustomStartDate(e.target.value)
                      setCurrentPage(0)
                    }}
                    className="px-3 py-2 bg-background border border-navy-500/50 text-white rounded-brand focus-ring text-sm"
                    placeholder="Start Date"
                    disabled={!selectedTable}
                  />
                  <span className="text-gray-400">to</span>
                  <input
                    type="date"
                    value={customEndDate}
                    onChange={(e) => {
                      setCustomEndDate(e.target.value)
                      setCurrentPage(0)
                    }}
                    className="px-3 py-2 bg-background border border-navy-500/50 text-white rounded-brand focus-ring text-sm"
                    placeholder="End Date"
                    disabled={!selectedTable}
                  />
                </div>
              )}

              <Button
                variant="secondary"
                size="sm"
                onClick={handleExport}
                disabled={!tableData || tableData.data.length === 0}
              >
                <Download className="w-4 h-4 mr-2" />
                Export CSV
              </Button>
            </div>

            {/* Info Bar */}
            {tableData && (
              <div className="mt-3 pt-3 border-t border-navy-500/30 flex items-center justify-between">
                <p className="text-xs text-gray-400">
                  {searchQuery && (
                    <>
                      <span className="text-cyan-400 font-medium">Filtered:</span> {tableData.filtered_rows.toLocaleString()} of {tableData.total_rows.toLocaleString()} rows
                    </>
                  )}
                  {!searchQuery && dateRange !== 'all' && (
                    <>
                      <span className="text-cyan-400 font-medium">Showing:</span> {dateRange === 'today' ? "Today's" : dateRange === '7days' ? 'Last 7 days' : dateRange === '30days' ? 'Last 30 days' : 'Last 90 days'} data
                    </>
                  )}
                </p>
                {totalPages > 1 && (
                  <div className="flex items-center gap-2">
                    <Button
                      variant="tertiary"
                      size="sm"
                      onClick={() => setCurrentPage(Math.max(0, currentPage - 1))}
                      disabled={currentPage === 0 || isLoading}
                    >
                      Previous
                    </Button>
                    <span className="text-xs text-gray-400">
                      Page {currentPage + 1} of {totalPages}
                    </span>
                    <Button
                      variant="tertiary"
                      size="sm"
                      onClick={() => setCurrentPage(Math.min(totalPages - 1, currentPage + 1))}
                      disabled={currentPage >= totalPages - 1 || isLoading}
                    >
                      Next
                    </Button>
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Error State */}
          {error && (
            <div className="bg-red-500/10 border border-red-500/30 rounded-brand-lg p-4 mb-4 flex items-center gap-3">
              <AlertCircle className="w-5 h-5 text-red-400 flex-shrink-0" />
              <div>
                <p className="text-red-400 font-medium">Error Loading Data</p>
                <p className="text-red-300 text-sm mt-1">{error}</p>
                <Button variant="tertiary" size="sm" onClick={loadTableData} className="mt-2">
                  Try Again
                </Button>
              </div>
            </div>
          )}

          {/* Loading State */}
          {isLoading && (
            <div className="bg-surface rounded-brand-lg shadow-glow p-12 border border-navy-500/30 text-center">
              <div className="inline-block animate-spin rounded-full h-8 w-8 border-b-2 border-cyan-500 mb-3"></div>
              <p className="text-gray-400">Loading data...</p>
            </div>
          )}

          {/* Table */}
          {!isLoading && tableData && tableData.data.length > 0 && (
            <div className="bg-surface rounded-brand-lg shadow-glow overflow-hidden border border-navy-500/30">
              <div className="overflow-x-auto">
                <table className="w-full">
                  <thead className="bg-navy-700/50 border-b border-navy-500/50">
                    <tr>
                      {tableData.columns.map((column) => (
                        <th
                          key={column}
                          className="px-4 py-3 text-left text-xs font-semibold text-cyan-400 uppercase tracking-wider whitespace-nowrap cursor-pointer hover:bg-navy-700/70 transition-colors select-none"
                          onClick={() => handleColumnSort(column)}
                        >
                          <div className="flex items-center gap-1">
                            {column.replace(/_/g, ' ')}
                            {sortBy === column ? (
                              sortOrder === 'asc' ? (
                                <ArrowUp className="w-3 h-3" />
                              ) : (
                                <ArrowDown className="w-3 h-3" />
                              )
                            ) : (
                              <ArrowUpDown className="w-3 h-3 opacity-30" />
                            )}
                          </div>
                        </th>
                      ))}
                      <th className="px-4 py-3 w-10"></th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-navy-500/30">
                    {tableData.data.map((row: any, idx: number) => (
                      <tr
                        key={idx}
                        className="hover:bg-navy-700/30 transition-colors cursor-pointer"
                        onClick={() => handleRowClick(row)}
                      >
                        {tableData.columns.map((column: string) => {
                          const value = row[column]
                          return (
                            <td key={column} className="px-4 py-3 text-sm text-gray-300 whitespace-nowrap">
                              {value === '' || value === null || value === undefined
                                ? '-'
                                : typeof value === 'number'
                                ? value.toLocaleString()
                                : String(value).length > 50
                                ? String(value).substring(0, 50) + '...'
                                : String(value)}
                            </td>
                          )
                        })}
                        <td className="px-4 py-3">
                          <ChevronRight className="w-4 h-4 text-gray-500" />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <div className="px-4 py-3 bg-navy-700/30 border-t border-navy-500/30 text-sm text-gray-400">
                Showing {tableData.data.length} rows
                {tableData.filtered_rows > tableData.data.length &&
                  ` of ${tableData.filtered_rows.toLocaleString()} filtered`}
              </div>
            </div>
          )}

          {/* Empty State */}
          {!isLoading && tableData && tableData.data.length === 0 && (
            <div className="bg-surface rounded-brand-lg shadow-glow p-12 border border-navy-500/30 text-center">
              <DatabaseIcon className="w-12 h-12 text-gray-600 mx-auto mb-3" />
              <p className="text-gray-400">No data found</p>
              <p className="text-gray-500 text-sm mt-1">
                {searchQuery ? 'Try adjusting your search query' : 'This table is empty'}
              </p>
            </div>
          )}
          </div>
        </div>
      </main>

      {/* Row Drawer */}
      {selectedRow && (
        <aside className="w-96 bg-surface border-l border-navy-500/30 p-6 overflow-y-auto">
          <div className="flex items-center justify-between mb-6">
            <h3 className="text-lg font-semibold text-white">Row Details</h3>
            <button
              onClick={() => setSelectedRow(null)}
              className="text-gray-400 hover:text-white transition-colors text-xl leading-none"
            >
              ×
            </button>
          </div>

          <div className="space-y-4">
            {Object.entries(selectedRow).map(([key, value]) => (
              <div key={key}>
                <label className="block text-xs font-medium text-cyan-400 uppercase mb-1 tracking-wider">
                  {key.replace(/_/g, ' ')}
                </label>
                <div className="text-sm text-white bg-background px-3 py-2 rounded-brand border border-navy-500/30 break-words">
                  {value === '' || value === null || value === undefined
                    ? '-'
                    : typeof value === 'number'
                    ? value.toLocaleString()
                    : typeof value === 'boolean'
                    ? value ? 'Yes' : 'No'
                    : String(value)}
                </div>
              </div>
            ))}
          </div>
        </aside>
      )}
    </div>
  )
}
