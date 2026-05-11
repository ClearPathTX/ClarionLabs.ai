import React from 'react'
import { X, Edit, CheckSquare, Trash2, UserCheck, UserCog, Tag, Mail } from 'lucide-react'

interface BulkSelectToolbarProps {
  selectedCount: number
  onClearSelection: () => void
  onBulkEdit: () => void
  onBulkStatusChange: (status: string) => void
  onBulkVobMark: () => void
  onBulkDelete: () => void
  onChangeOwner?: () => void
  onAssignLabel?: () => void
  onSendEmail?: () => void
  hideDelete?: boolean
}

const BulkSelectToolbar: React.FC<BulkSelectToolbarProps> = ({
  selectedCount,
  onClearSelection,
  onBulkEdit,
  onBulkStatusChange,
  onBulkVobMark,
  onBulkDelete,
  onChangeOwner,
  onAssignLabel,
  onSendEmail,
  hideDelete,
}) => {
  if (selectedCount === 0) return null

  return (
    <div className="fixed bottom-6 left-1/2 transform -translate-x-1/2 z-50">
      <div className="bg-(--surface) border border-(--hairline-2)/60 rounded-full shadow-2xl shadow-black/30 px-6 py-3 flex items-center gap-4">
        {/* Selection count */}
        <div className="flex items-center gap-2 pr-4 border-r border-(--hairline-2)">
          <CheckSquare className="h-5 w-5 text-(--accent)" />
          <span className="text-(--ink) font-medium">
            {selectedCount} prospect{selectedCount !== 1 ? 's' : ''} selected
          </span>
        </div>

        {/* Action buttons */}
        <div className="flex items-center gap-2">
          {/* Bulk Edit */}
          <button
            onClick={onBulkEdit}
            className="flex items-center gap-2 px-4 py-2 bg-(--surface-3) hover:bg-(--surface-3)/50 text-(--ink) rounded-full transition-colors"
          >
            <Edit className="h-4 w-4" />
            <span>Edit</span>
          </button>

          {/* Quick Status Change */}
          <div className="relative group">
            <button className="flex items-center gap-2 px-4 py-2 bg-(--surface-3) hover:bg-(--surface-3)/50 text-(--ink) rounded-full transition-colors">
              <span>Status</span>
              <svg className="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
              </svg>
            </button>
            {/* Dropdown */}
            <div className="absolute bottom-full left-0 mb-2 hidden group-hover:block z-[60]">
              <div className="bg-(--surface-2) border border-(--hairline-2) rounded-xl shadow-xl py-1 min-w-[140px] max-h-48 overflow-y-auto">
                {['new', 'contacted', 'qualified', 'vob', 'admitted', 'lost'].map((status) => (
                  <button
                    key={status}
                    onClick={() => onBulkStatusChange(status)}
                    className="w-full px-4 py-2 text-left text-(--ink-soft) hover:bg-(--surface-3) hover:text-(--ink) capitalize"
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
            className="flex items-center gap-2 px-4 py-2 bg-(--ok-soft) hover:bg-(--ok-soft) text-(--ok) rounded-full transition-colors"
          >
            <UserCheck className="h-4 w-4" />
            <span>Mark VOB</span>
          </button>

          {/* Change Owner */}
          {onChangeOwner && (
            <button
              onClick={onChangeOwner}
              className="flex items-center gap-2 px-4 py-2 bg-(--surface-3) hover:bg-(--surface-3)/50 text-(--ink) rounded-full transition-colors"
            >
              <UserCog className="h-4 w-4" />
              <span>Change Owner</span>
            </button>
          )}

          {/* Assign Label */}
          {onAssignLabel && (
            <button
              onClick={onAssignLabel}
              className="flex items-center gap-2 px-4 py-2 bg-(--surface-3) hover:bg-(--surface-3)/50 text-(--ink) rounded-full transition-colors"
            >
              <Tag className="h-4 w-4" />
              <span>Assign Label</span>
            </button>
          )}

          {/* Send Email */}
          {onSendEmail && (
            <button
              onClick={onSendEmail}
              className="flex items-center gap-2 px-4 py-2 bg-(--surface-3) hover:bg-(--surface-3)/50 text-(--ink) rounded-full transition-colors"
            >
              <Mail className="h-4 w-4" />
              <span>Send Email</span>
            </button>
          )}

          {/* Delete */}
          {!hideDelete && (
            <button
              onClick={onBulkDelete}
              className="flex items-center gap-2 px-4 py-2 bg-(--crit-soft) hover:bg-(--crit-soft) text-(--crit) rounded-full transition-colors"
            >
              <Trash2 className="h-4 w-4" />
              <span>Delete</span>
            </button>
          )}
        </div>

        {/* Clear selection */}
        <button
          onClick={onClearSelection}
          className="p-2 hover:bg-(--surface-3) rounded-full transition-colors ml-2"
          title="Clear selection"
        >
          <X className="h-5 w-5 text-(--ink-soft) hover:text-(--ink)" />
        </button>
      </div>
    </div>
  )
}

export default BulkSelectToolbar
