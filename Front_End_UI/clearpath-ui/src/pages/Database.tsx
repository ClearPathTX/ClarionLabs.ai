import { useState, useEffect, useMemo } from 'react'
import { useNavigate } from 'react-router-dom'
import { Download, ChevronRight, Calendar, Database as DatabaseIcon, AlertCircle, ArrowUpDown, ArrowUp, ArrowDown, Search, Filter, X, Table2, Columns, Rows3, HardDrive } from 'lucide-react'
import { Button } from '../components/ui/Button'
import { Input } from '../components/ui/Input'
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from '../components/ui/Select'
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
  }

  // Calculate active filters count
  const activeFiltersCount = useMemo(() => {
    let count = 0
    if (searchQuery) count++
    if (dateRange !== 'all') count++
    if (customStartDate || customEndDate) count++
    return count
  }, [searchQuery, dateRange, customStartDate, customEndDate])

  // Clear all filters
  const clearAllFilters = () => {
    setSearchQuery('')
    setDateRange('all')
    setCustomStartDate('')
    setCustomEndDate('')
    setCurrentPage(0)
  }

  const totalPages = tableData ? Math.ceil(tableData.filtered_rows / pageSize) : 0

  // Get selected table info
  const selectedTableInfo = tables.find(t => t.name === selectedTable)

  // Calculate total rows across all tables
  const totalRowsAllTables = tables.reduce((sum, t) => sum + t.row_count, 0)

  return (
    <div className="min-h-screen flex bg-gradient-to-br from-navy-950 via-navy-900 to-navy-950">
      {/* Sidebar */}
      <aside className="w-72 bg-navy-900/80 border-r border-cyan-500/20 p-4 overflow-y-auto backdrop-blur-xl">
        <div className="flex items-center gap-2 mb-4 pb-3 border-b border-navy-500/30">
          <div className="p-2 rounded-lg bg-cyan-500/20 border border-cyan-500/30">
            <DatabaseIcon className="w-4 h-4 text-cyan-400" />
          </div>
          <div>
            <h3 className="text-sm font-semibold text-white">AWS RDS Tables</h3>
            <p className="text-xs text-cyan-400/60">{tables.length} tables available</p>
          </div>
        </div>

        {isLoading && tables.length === 0 ? (
          <div className="text-sm text-gray-400 text-center py-4">Loading tables...</div>
        ) : error && tables.length === 0 ? (
          <div className="text-sm text-red-400 text-center py-4">{error}</div>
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
                className={`w-full text-left px-3 py-2.5 text-sm rounded-xl transition-all ${
                  selectedTable === table.name
                    ? 'bg-gradient-to-r from-cyan-500/30 to-blue-500/30 text-white border-2 border-cyan-500/40 shadow-lg shadow-cyan-500/10'
                    : 'text-gray-400 hover:bg-navy-700/50 hover:text-white border-2 border-transparent'
                }`}
                title={table.description}
              >
                <div className="flex flex-col gap-1">
                  <div className="flex items-center justify-between">
                    <span className="font-medium">{table.display_name}</span>
                    <span className={`text-xs px-2 py-0.5 rounded-full ${
                      selectedTable === table.name
                        ? 'bg-cyan-500/30 text-cyan-300'
                        : 'bg-navy-700/50 text-gray-500'
                    }`}>
                      {table.row_count.toLocaleString()}
                    </span>
                  </div>
                  {selectedTable === table.name && (
                    <div className="text-xs text-cyan-400/70 line-clamp-2">{table.description}</div>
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
            {/* KPI Cards */}
            <div className="grid grid-cols-1 md:grid-cols-4 gap-4 mb-6">
              {/* Total Tables */}
              <div className="p-5 rounded-2xl border-2 transition-all bg-gradient-to-br from-cyan-500/20 via-blue-500/10 to-navy-800/50 border-cyan-500/30 shadow-lg shadow-cyan-500/10 hover:border-cyan-400/50">
                <div className="flex items-center gap-3 mb-3">
                  <div className="p-2.5 rounded-xl bg-cyan-500/20 border border-cyan-500/30">
                    <Table2 className="w-5 h-5 text-cyan-400" />
                  </div>
                  <span className="text-sm font-medium text-cyan-300/80">Total Tables</span>
                </div>
                <div className="text-3xl font-bold text-white mb-1">{tables.length}</div>
                <p className="text-xs text-cyan-400/60">Available in database</p>
              </div>

              {/* Total Rows */}
              <div className="p-5 rounded-2xl border-2 transition-all bg-gradient-to-br from-blue-500/20 via-indigo-500/10 to-navy-800/50 border-blue-500/30 shadow-lg shadow-blue-500/10 hover:border-blue-400/50">
                <div className="flex items-center gap-3 mb-3">
                  <div className="p-2.5 rounded-xl bg-blue-500/20 border border-blue-500/30">
                    <Rows3 className="w-5 h-5 text-blue-400" />
                  </div>
                  <span className="text-sm font-medium text-blue-300/80">Total Rows</span>
                </div>
                <div className="text-3xl font-bold text-blue-400 mb-1">{totalRowsAllTables.toLocaleString()}</div>
                <p className="text-xs text-blue-400/60">Across all tables</p>
              </div>

              {/* Selected Table Rows */}
              <div className="p-5 rounded-2xl border-2 transition-all bg-gradient-to-br from-green-500/20 via-emerald-500/10 to-navy-800/50 border-green-500/30 shadow-lg shadow-green-500/10 hover:border-green-400/50">
                <div className="flex items-center gap-3 mb-3">
                  <div className="p-2.5 rounded-xl bg-green-500/20 border border-green-500/30">
                    <HardDrive className="w-5 h-5 text-green-400" />
                  </div>
                  <span className="text-sm font-medium text-green-300/80">Table Rows</span>
                </div>
                <div className="text-3xl font-bold text-green-400 mb-1">
                  {tableData ? tableData.filtered_rows.toLocaleString() : '—'}
                </div>
                <p className="text-xs text-green-400/60">{selectedTableInfo?.display_name || 'Select a table'}</p>
              </div>

              {/* Columns */}
              <div className="p-5 rounded-2xl border-2 transition-all bg-gradient-to-br from-purple-500/20 via-violet-500/10 to-navy-800/50 border-purple-500/30 shadow-lg shadow-purple-500/10 hover:border-purple-400/50">
                <div className="flex items-center gap-3 mb-3">
                  <div className="p-2.5 rounded-xl bg-purple-500/20 border border-purple-500/30">
                    <Columns className="w-5 h-5 text-purple-400" />
                  </div>
                  <span className="text-sm font-medium text-purple-300/80">Columns</span>
                </div>
                <div className="text-3xl font-bold text-purple-400 mb-1">
                  {tableData ? tableData.columns.length : '—'}
                </div>
                <p className="text-xs text-purple-400/60">In current table</p>
              </div>
            </div>

            {/* Filters and Search */}
            <div className="rounded-2xl border-2 border-navy-500/40 bg-gradient-to-br from-navy-800/80 via-navy-800/60 to-navy-900/80 p-6 mb-6 shadow-lg relative overflow-hidden">
              <div className="absolute top-0 left-0 right-0 h-1 bg-gradient-to-r from-cyan-500/50 via-blue-500/50 to-purple-500/50"></div>

              <div className="flex items-center gap-2 mb-4">
                <div className="p-2 rounded-lg bg-cyan-500/20 border border-cyan-500/30">
                  <Filter className="w-4 h-4 text-cyan-400" />
                </div>
                <span className="text-sm font-semibold text-white">Search & Filter</span>
                {activeFiltersCount > 0 && (
                  <span className="px-2 py-0.5 rounded-full bg-cyan-500/20 text-cyan-400 text-xs font-medium border border-cyan-500/30">
                    {activeFiltersCount} active
                  </span>
                )}
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4 mb-4">
                <div className="lg:col-span-2">
                  <div className="relative">
                    <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-cyan-400" />
                    <Input
                      placeholder="Search table data..."
                      value={searchQuery}
                      onChange={(e) => setSearchQuery(e.target.value)}
                      className="pl-10 bg-navy-900/50 border-navy-500/50 focus:border-cyan-500/50 focus:ring-cyan-500/20"
                      disabled={!selectedTable}
                    />
                  </div>
                </div>

                {/* Date Range Picker */}
                <div className="flex items-center gap-2">
                  <Calendar className="w-4 h-4 text-cyan-500 flex-shrink-0" />
                  <Select
                    value={dateRange}
                    onValueChange={(val: string) => {
                      setDateRange(val)
                      if (val !== 'custom') {
                        setCustomStartDate('')
                        setCustomEndDate('')
                      }
                      setCurrentPage(0)
                    }}
                    disabled={!selectedTable}
                  >
                    <SelectTrigger className="flex-1 px-4 py-2.5 bg-navy-900/50 border-2 border-navy-500/40 text-white rounded-xl focus:border-cyan-500/50 focus:outline-none focus:ring-2 focus:ring-cyan-500/20 transition-all text-sm">
                      <SelectValue placeholder="All Time" />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="all">All Time</SelectItem>
                      <SelectItem value="today">Today</SelectItem>
                      <SelectItem value="7days">Last 7 Days</SelectItem>
                      <SelectItem value="30days">Last 30 Days</SelectItem>
                      <SelectItem value="90days">Last 90 Days</SelectItem>
                      <SelectItem value="custom">Custom Range</SelectItem>
                    </SelectContent>
                  </Select>
                </div>

                <Button
                  variant="secondary"
                  size="sm"
                  onClick={handleExport}
                  disabled={!tableData || tableData.data.length === 0}
                  className="h-[42px]"
                >
                  <Download className="w-4 h-4 mr-2" />
                  Export CSV
                </Button>
              </div>

              {/* Custom Date Range Inputs */}
              {dateRange === 'custom' && (
                <div className="flex items-center gap-3 mb-4 p-3 bg-navy-900/30 rounded-xl border border-navy-500/30">
                  <Calendar className="w-4 h-4 text-cyan-400" />
                  <input
                    type="date"
                    value={customStartDate}
                    onChange={(e) => {
                      setCustomStartDate(e.target.value)
                      setCurrentPage(0)
                    }}
                    className="px-3 py-2 bg-navy-800 border border-navy-500/50 text-white rounded-lg focus:border-cyan-500/50 focus:outline-none text-sm"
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
                    className="px-3 py-2 bg-navy-800 border border-navy-500/50 text-white rounded-lg focus:border-cyan-500/50 focus:outline-none text-sm"
                    placeholder="End Date"
                    disabled={!selectedTable}
                  />
                </div>
              )}

              {/* Active Filters */}
              {activeFiltersCount > 0 && (
                <div className="flex items-center justify-between pt-4 border-t border-navy-500/30">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="text-xs text-gray-400 flex items-center gap-1">
                      <Filter className="w-3 h-3" />
                      Active filters:
                    </span>
                    {searchQuery && (
                      <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-cyan-500/20 text-cyan-300 text-xs font-medium border border-cyan-500/30">
                        Search: "{searchQuery.substring(0, 20)}{searchQuery.length > 20 ? '...' : ''}"
                        <button
                          onClick={() => setSearchQuery('')}
                          className="ml-1 hover:text-red-400 transition-colors"
                        >
                          <X className="w-3 h-3" />
                        </button>
                      </span>
                    )}
                    {dateRange !== 'all' && (
                      <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-amber-500/20 text-amber-300 text-xs font-medium border border-amber-500/30">
                        <Calendar className="w-3 h-3" />
                        {dateRange === 'today' ? 'Today' :
                         dateRange === '7days' ? 'Last 7 days' :
                         dateRange === '30days' ? 'Last 30 days' :
                         dateRange === '90days' ? 'Last 90 days' : 'Custom range'}
                        <button
                          onClick={() => {
                            setDateRange('all')
                            setCustomStartDate('')
                            setCustomEndDate('')
                          }}
                          className="ml-1 hover:text-red-400 transition-colors"
                        >
                          <X className="w-3 h-3" />
                        </button>
                      </span>
                    )}
                  </div>
                  <button
                    onClick={clearAllFilters}
                    className="px-3 py-1.5 rounded-lg bg-red-500/20 text-red-300 text-xs font-medium border border-red-500/30 hover:bg-red-500/30 transition-all"
                  >
                    Clear All
                  </button>
                </div>
              )}
            </div>

            {/* Error State */}
            {error && (
              <div className="mb-6 rounded-2xl border-2 border-red-500/40 bg-gradient-to-br from-red-500/20 via-red-500/10 to-navy-900/80 p-6 shadow-lg shadow-red-500/10">
                <div className="flex items-center gap-3">
                  <div className="p-2 rounded-lg bg-red-500/20 border border-red-500/30">
                    <AlertCircle className="w-5 h-5 text-red-400" />
                  </div>
                  <div>
                    <p className="text-red-400 font-medium">Error Loading Data</p>
                    <p className="text-red-400/70 text-sm">{error}</p>
                  </div>
                  <Button variant="tertiary" size="sm" onClick={loadTableData} className="ml-auto">
                    Try Again
                  </Button>
                </div>
              </div>
            )}

            {/* Loading State */}
            {isLoading && (
              <div className="mb-6 rounded-2xl border-2 border-cyan-500/30 bg-gradient-to-br from-cyan-500/10 via-blue-500/5 to-navy-900/80 p-12 shadow-lg shadow-cyan-500/10">
                <div className="text-center">
                  <div className="relative inline-block mb-4">
                    <div className="w-12 h-12 rounded-full border-4 border-cyan-500/30 border-t-cyan-400 animate-spin"></div>
                    <div className="absolute inset-0 w-12 h-12 rounded-full border-4 border-transparent border-b-blue-500/50 animate-spin" style={{ animationDirection: 'reverse', animationDuration: '1.5s' }}></div>
                  </div>
                  <p className="text-cyan-300 font-medium">Loading data...</p>
                  <p className="text-cyan-400/50 text-sm mt-1">Please wait while we fetch your data</p>
                </div>
              </div>
            )}

            {/* Table */}
            {!isLoading && tableData && tableData.data.length > 0 && (
              <div className="rounded-2xl border-2 border-navy-500/40 bg-gradient-to-br from-navy-800/80 via-navy-800/60 to-navy-900/80 shadow-lg overflow-hidden">
                {/* Table Header */}
                <div className="px-6 py-4 border-b border-navy-500/30 bg-gradient-to-r from-navy-800/50 to-navy-700/50">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-3">
                      <div className="p-2 rounded-lg bg-cyan-500/20 border border-cyan-500/30">
                        <DatabaseIcon className="w-4 h-4 text-cyan-400" />
                      </div>
                      <div>
                        <h3 className="text-lg font-semibold text-white">{selectedTableInfo?.display_name || selectedTable}</h3>
                        <p className="text-xs text-cyan-400/70">
                          Showing {(currentPage * pageSize + 1).toLocaleString()}-{Math.min((currentPage + 1) * pageSize, tableData.filtered_rows).toLocaleString()} of {tableData.filtered_rows.toLocaleString()} rows
                        </p>
                      </div>
                    </div>
                    {totalPages > 1 && (
                      <div className="px-3 py-1.5 rounded-lg bg-navy-700/50 border border-navy-500/40">
                        <span className="text-sm text-gray-300">
                          Page <span className="text-cyan-400 font-medium">{currentPage + 1}</span> of <span className="text-cyan-400 font-medium">{totalPages}</span>
                        </span>
                      </div>
                    )}
                  </div>
                </div>

                <div className="overflow-x-auto">
                  <table className="w-full">
                    <thead className="bg-gradient-to-r from-navy-800/80 to-navy-700/80 border-b border-navy-500/40">
                      <tr>
                        {tableData.columns.map((column) => (
                          <th
                            key={column}
                            className="px-4 py-4 text-left text-xs font-bold text-cyan-400 uppercase tracking-wider whitespace-nowrap cursor-pointer hover:bg-navy-700/50 transition-colors select-none"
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
                        <th className="px-4 py-4 w-10"></th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-navy-500/20">
                      {tableData.data.map((row: any, idx: number) => (
                        <tr
                          key={idx}
                          className={`
                            transition-all duration-200 cursor-pointer
                            ${idx % 2 === 0 ? 'bg-navy-800/30' : 'bg-navy-800/10'}
                            ${selectedRow === row ? 'bg-cyan-500/10 border-l-4 border-cyan-500' : 'border-l-4 border-transparent'}
                            hover:bg-gradient-to-r hover:from-cyan-500/10 hover:to-blue-500/10
                            hover:border-cyan-500/70
                            group
                          `}
                          onClick={() => handleRowClick(row)}
                        >
                          {tableData.columns.map((column: string) => {
                            const value = row[column]
                            return (
                              <td key={column} className="px-4 py-3 text-sm text-gray-300 whitespace-nowrap group-hover:text-white transition-colors">
                                {value === '' || value === null || value === undefined
                                  ? <span className="text-gray-600">—</span>
                                  : typeof value === 'number'
                                  ? value.toLocaleString()
                                  : String(value).length > 50
                                  ? String(value).substring(0, 50) + '...'
                                  : String(value)}
                              </td>
                            )
                          })}
                          <td className="px-4 py-3">
                            <ChevronRight className="w-4 h-4 text-gray-500 group-hover:text-cyan-400 transition-colors" />
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                {/* Pagination */}
                {totalPages > 1 && (
                  <div className="px-6 py-4 border-t border-navy-500/30 bg-gradient-to-r from-navy-800/50 to-navy-700/50 flex items-center justify-between">
                    <button
                      onClick={() => setCurrentPage(Math.max(0, currentPage - 1))}
                      disabled={currentPage === 0 || isLoading}
                      className={`
                        px-4 py-2 rounded-xl text-sm font-medium transition-all
                        ${currentPage === 0 || isLoading
                          ? 'bg-navy-700/30 text-gray-500 cursor-not-allowed border border-navy-500/30'
                          : 'bg-gradient-to-r from-cyan-500/20 to-blue-500/20 text-cyan-300 border border-cyan-500/30 hover:border-cyan-400/50 hover:shadow-lg hover:shadow-cyan-500/10'
                        }
                      `}
                    >
                      ← Previous
                    </button>
                    <div className="flex items-center gap-2">
                      {Array.from({ length: Math.min(5, totalPages) }, (_, i) => {
                        let pageNum
                        if (totalPages <= 5) {
                          pageNum = i
                        } else if (currentPage <= 2) {
                          pageNum = i
                        } else if (currentPage >= totalPages - 3) {
                          pageNum = totalPages - 5 + i
                        } else {
                          pageNum = currentPage - 2 + i
                        }
                        return (
                          <button
                            key={pageNum}
                            onClick={() => setCurrentPage(pageNum)}
                            disabled={isLoading}
                            className={`
                              w-10 h-10 rounded-xl text-sm font-medium transition-all
                              ${currentPage === pageNum
                                ? 'bg-gradient-to-r from-cyan-500 to-blue-500 text-white shadow-lg shadow-cyan-500/20'
                                : 'bg-navy-700/30 text-gray-400 border border-navy-500/30 hover:border-cyan-500/30 hover:text-cyan-300'
                              }
                            `}
                          >
                            {pageNum + 1}
                          </button>
                        )
                      })}
                    </div>
                    <button
                      onClick={() => setCurrentPage(Math.min(totalPages - 1, currentPage + 1))}
                      disabled={currentPage >= totalPages - 1 || isLoading}
                      className={`
                        px-4 py-2 rounded-xl text-sm font-medium transition-all
                        ${currentPage >= totalPages - 1 || isLoading
                          ? 'bg-navy-700/30 text-gray-500 cursor-not-allowed border border-navy-500/30'
                          : 'bg-gradient-to-r from-cyan-500/20 to-blue-500/20 text-cyan-300 border border-cyan-500/30 hover:border-cyan-400/50 hover:shadow-lg hover:shadow-cyan-500/10'
                        }
                      `}
                    >
                      Next →
                    </button>
                  </div>
                )}
              </div>
            )}

            {/* Empty State */}
            {!isLoading && tableData && tableData.data.length === 0 && (
              <div className="rounded-2xl border-2 border-navy-500/40 bg-gradient-to-br from-navy-800/80 via-navy-800/60 to-navy-900/80 p-12 shadow-lg">
                <div className="text-center">
                  <div className="inline-flex items-center justify-center w-16 h-16 rounded-2xl bg-gradient-to-br from-cyan-500/20 to-blue-500/20 border-2 border-cyan-500/30 mb-4">
                    <DatabaseIcon className="w-8 h-8 text-cyan-400" />
                  </div>
                  <p className="text-white text-lg font-medium mb-1">No data found</p>
                  <p className="text-gray-400 text-sm">
                    {searchQuery ? 'Try adjusting your search query' : 'This table is empty'}
                  </p>
                  {activeFiltersCount > 0 && (
                    <button
                      onClick={clearAllFilters}
                      className="mt-4 px-4 py-2 rounded-xl bg-gradient-to-r from-cyan-500/20 to-blue-500/20 text-cyan-300 text-sm font-medium border border-cyan-500/30 hover:border-cyan-400/50 transition-all"
                    >
                      Clear all filters
                    </button>
                  )}
                </div>
              </div>
            )}
          </div>
        </div>
      </main>

      {/* Row Drawer */}
      {selectedRow && (
        <aside className="w-[420px] bg-gradient-to-br from-navy-900/95 via-navy-800/95 to-navy-900/95 border-l border-cyan-500/20 overflow-y-auto backdrop-blur-xl">
          <div className="sticky top-0 z-10 px-6 py-4 border-b border-navy-500/30 bg-gradient-to-r from-navy-800/90 to-navy-700/90 backdrop-blur-xl">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-3">
                <div className="p-2 rounded-lg bg-cyan-500/20 border border-cyan-500/30">
                  <DatabaseIcon className="w-4 h-4 text-cyan-400" />
                </div>
                <h3 className="text-lg font-semibold text-white">Row Details</h3>
              </div>
              <button
                onClick={() => setSelectedRow(null)}
                className="p-2 rounded-lg bg-navy-700/50 hover:bg-red-500/20 text-gray-400 hover:text-red-400 transition-all border border-navy-500/30 hover:border-red-500/30"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
          </div>

          <div className="p-6 space-y-4">
            {Object.entries(selectedRow).map(([key, value]) => (
              <div key={key} className="p-4 rounded-xl bg-navy-800/50 border border-navy-500/30 hover:border-cyan-500/30 transition-colors">
                <label className="block text-xs font-medium text-cyan-400 uppercase mb-2 tracking-wider">
                  {key.replace(/_/g, ' ')}
                </label>
                <div className="text-sm text-white break-words">
                  {value === '' || value === null || value === undefined
                    ? <span className="text-gray-500 italic">—</span>
                    : typeof value === 'number'
                    ? value.toLocaleString()
                    : typeof value === 'boolean'
                    ? (
                      <span className={`inline-flex items-center px-2.5 py-1 rounded-lg text-xs font-medium border ${
                        value
                          ? 'bg-green-500/20 text-green-300 border-green-500/30'
                          : 'bg-gray-500/20 text-gray-300 border-gray-500/30'
                      }`}>
                        {value ? 'Yes' : 'No'}
                      </span>
                    )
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
