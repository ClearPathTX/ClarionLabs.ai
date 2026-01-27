import React from 'react'
import { X, Edit, CheckSquare, Trash2, UserCheck } from 'lucide-react'

interface BulkSelectToolbarProps {
  selectedCount: number
  onClearSelection: () => void
  onBulkEdit: () => void
  onBulkStatusChange: (status: string) => void
  onBulkVobMark: () => void
  onBulkDelete: () => void
}

const BulkSelectToolbar: React.FC<BulkSelectToolbarProps> = ({
  selectedCount,
  onClearSelection,
  onBulkEdit,
  onBulkStatusChange,
  onBulkVobMark,
  onBulkDelete,
}) => {
  if (selectedCount === 0) return null

  return (
    <div className="fixed bottom-6 left-1/2 transform -translate-x-1/2 z-50">
      <div className="bg-navy-900/95 backdrop-blur-xl border border-cyan-500/30 rounded-xl shadow-2xl shadow-cyan-500/20 px-6 py-4 flex items-center gap-4">
        {/* Selection count */}
        <div className="flex items-center gap-2 pr-4 border-r border-navy-600">
          <CheckSquare className="h-5 w-5 text-cyan-400" />
          <span className="text-white font-medium">
            {selectedCount} lead{selectedCount !== 1 ? 's' : ''} selected
          </span>
        </div>

        {/* Action buttons */}
        <div className="flex items-center gap-2">
          {/* Bulk Edit */}
          <button
            onClick={onBulkEdit}
            className="flex items-center gap-2 px-4 py-2 bg-navy-700/50 hover:bg-navy-600/50 text-white rounded-lg transition-colors"
          >
            <Edit className="h-4 w-4" />
            <span>Edit</span>
          </button>

          {/* Quick Status Change */}
          <div className="relative group">
            <button className="flex items-center gap-2 px-4 py-2 bg-navy-700/50 hover:bg-navy-600/50 text-white rounded-lg transition-colors">
              <span>Status</span>
              <svg className="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
              </svg>
            </button>
            {/* Dropdown */}
            <div className="absolute bottom-full left-0 mb-2 hidden group-hover:block">
              <div className="bg-navy-800 border border-navy-600 rounded-lg shadow-xl py-1 min-w-[140px]">
                {['new', 'contacted', 'qualified', 'vob', 'admitted', 'lost'].map((status) => (
                  <button
                    key={status}
                    onClick={() => onBulkStatusChange(status)}
                    className="w-full px-4 py-2 text-left text-gray-300 hover:bg-navy-700 hover:text-white capitalize"
                  >
                    {status}
                  </button>
                ))}
              </div>
            </div>
          </div>

          {/* Mark VOB Verified */}
          <button
            onClick={onBulkVobMark}
            className="flex items-center gap-2 px-4 py-2 bg-green-600/30 hover:bg-green-600/50 text-green-400 rounded-lg transition-colors"
          >
            <UserCheck className="h-4 w-4" />
            <span>Mark VOB</span>
          </button>

          {/* Delete */}
          <button
            onClick={onBulkDelete}
            className="flex items-center gap-2 px-4 py-2 bg-red-600/30 hover:bg-red-600/50 text-red-400 rounded-lg transition-colors"
          >
            <Trash2 className="h-4 w-4" />
            <span>Delete</span>
          </button>
        </div>

        {/* Clear selection */}
        <button
          onClick={onClearSelection}
          className="p-2 hover:bg-navy-700/50 rounded-lg transition-colors ml-2"
          title="Clear selection"
        >
          <X className="h-5 w-5 text-gray-400 hover:text-white" />
        </button>
      </div>
    </div>
  )
}

export default BulkSelectToolbar
