import React from 'react'
import {
  Search,
  Users,
  FolderOpen,
  FileText,
  Globe,
  Plus,
  Clock
} from 'lucide-react'
import { Button } from './Button'
import { cn } from '../../lib/utils'

type EmptyStateType =
  | 'no-leads'
  | 'no-search-results'
  | 'no-saved-leads'
  | 'no-folders'
  | 'no-website-leads'
  | 'no-search-history'
  | 'folder-empty'
  | 'custom'

interface EmptyStateProps {
  type?: EmptyStateType
  title?: string
  description?: string
  icon?: React.ReactNode
  action?: {
    label: string
    onClick: () => void
    variant?: 'primary' | 'secondary'
  }
  secondaryAction?: {
    label: string
    onClick: () => void
  }
  className?: string
}

const defaultStates: Record<EmptyStateType, { title: string; description: string; icon: React.ReactNode }> = {
  'no-leads': {
    title: 'No leads found',
    description: 'Try adjusting your search filters or start a new search to find potential leads.',
    icon: <Users className="w-12 h-12" />,
  },
  'no-search-results': {
    title: 'No results found',
    description: 'We couldn\'t find any businesses matching your search. Try a different location or business type.',
    icon: <Search className="w-12 h-12" />,
  },
  'no-saved-leads': {
    title: 'No saved leads yet',
    description: 'Start prospecting to find and save leads. Your saved leads will appear here for easy management.',
    icon: <Users className="w-12 h-12" />,
  },
  'no-folders': {
    title: 'No folders yet',
    description: 'Create folders to organize your leads by campaign, status, or any criteria that works for you.',
    icon: <FolderOpen className="w-12 h-12" />,
  },
  'no-website-leads': {
    title: 'No website leads yet',
    description: 'Website leads from contact forms and assessments will appear here when visitors submit their information.',
    icon: <Globe className="w-12 h-12" />,
  },
  'no-search-history': {
    title: 'No search history',
    description: 'Your previous searches will appear here. Start a new search to begin prospecting for leads.',
    icon: <Clock className="w-12 h-12" />,
  },
  'folder-empty': {
    title: 'This folder is empty',
    description: 'Add leads to this folder by selecting them and using the "Add to Folder" action.',
    icon: <FolderOpen className="w-12 h-12" />,
  },
  'custom': {
    title: 'Nothing here',
    description: 'There\'s nothing to display at the moment.',
    icon: <FileText className="w-12 h-12" />,
  },
}

export const EmptyState: React.FC<EmptyStateProps> = ({
  type = 'custom',
  title,
  description,
  icon,
  action,
  secondaryAction,
  className,
}) => {
  const defaults = defaultStates[type]

  return (
    <div className={cn(
      'flex flex-col items-center justify-center py-12 px-4 text-center',
      className
    )}>
      <div className="text-gray-500 mb-4">
        {icon || defaults.icon}
      </div>
      <h3 className="text-lg font-semibold text-gray-200 mb-2">
        {title || defaults.title}
      </h3>
      <p className="text-gray-400 max-w-md mb-6">
        {description || defaults.description}
      </p>
      {(action || secondaryAction) && (
        <div className="flex flex-wrap gap-3 justify-center">
          {action && (
            <Button
              variant={action.variant || 'primary'}
              onClick={action.onClick}
              size="md"
            >
              <Plus className="w-4 h-4 mr-2" />
              {action.label}
            </Button>
          )}
          {secondaryAction && (
            <Button
              variant="secondary"
              onClick={secondaryAction.onClick}
              size="md"
            >
              {secondaryAction.label}
            </Button>
          )}
        </div>
      )}
    </div>
  )
}

// Preset empty states for common use cases
export const NoLeadsEmptyState: React.FC<{ onStartSearch?: () => void }> = ({ onStartSearch }) => (
  <EmptyState
    type="no-saved-leads"
    action={onStartSearch ? { label: 'Start Searching', onClick: onStartSearch } : undefined}
  />
)

export const NoSearchResultsEmptyState: React.FC<{ onNewSearch?: () => void }> = ({ onNewSearch }) => (
  <EmptyState
    type="no-search-results"
    action={onNewSearch ? { label: 'New Search', onClick: onNewSearch } : undefined}
  />
)

export const NoFoldersEmptyState: React.FC<{ onCreateFolder?: () => void }> = ({ onCreateFolder }) => (
  <EmptyState
    type="no-folders"
    action={onCreateFolder ? { label: 'Create Folder', onClick: onCreateFolder } : undefined}
  />
)

export const FolderEmptyState: React.FC<{ onAddLeads?: () => void }> = ({ onAddLeads }) => (
  <EmptyState
    type="folder-empty"
    action={onAddLeads ? { label: 'Browse Leads', onClick: onAddLeads } : undefined}
  />
)

export const NoWebsiteLeadsEmptyState: React.FC = () => (
  <EmptyState type="no-website-leads" />
)

export const NoSearchHistoryEmptyState: React.FC<{ onStartSearch?: () => void }> = ({ onStartSearch }) => (
  <EmptyState
    type="no-search-history"
    action={onStartSearch ? { label: 'Start Search', onClick: onStartSearch } : undefined}
  />
)
