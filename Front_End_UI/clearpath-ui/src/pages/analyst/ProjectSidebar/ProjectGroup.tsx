import { Folder, FolderOpen, Inbox } from 'lucide-react'
import { type Project } from '../../../services/projectsApi'
import { type Conversation } from '../../../services/conversationApi'
import { ThreadRow } from './ThreadRow'
import { bucketThreads, BUCKET_ORDER, BUCKET_LABEL } from './grouping'

export interface ProjectGroupProps {
  /** null = "All threads" / inbox group */
  project: Project | null
  threads: Conversation[]
  expanded: boolean
  onToggleExpanded: () => void
  activeProjectId: number | null
  activeConversationId: number | null
  /** id is null for inbox group; numeric for projects */
  onSelectProject: (id: number | null) => void
  onSelectConversation: (id: number) => void
  onThreadUpdated: (updated: Conversation) => void
  /** Sentinel for inbox project id (= 0 in current code). */
  inboxProjectId: number
}

export function ProjectGroup({
  project,
  threads,
  expanded,
  onToggleExpanded,
  activeProjectId,
  activeConversationId,
  onSelectProject,
  onSelectConversation,
  onThreadUpdated,
  inboxProjectId,
}: ProjectGroupProps) {
  const isInbox = project === null
  const groupId = isInbox ? inboxProjectId : project.id
  const groupActive = activeProjectId === groupId
  const label = isInbox ? 'All threads' : project.name
  const count = isInbox ? threads.length : project.thread_count

  const grouped = expanded ? bucketThreads(threads) : null

  return (
    <div className="cla-proj-group">
      <div
        className={`cla-proj-row ${groupActive ? 'active' : ''}`}
        onClick={() => {
          onSelectProject(isInbox ? inboxProjectId : groupId)
          onToggleExpanded()
        }}
      >
        {isInbox ? (
          <Inbox size={14} />
        ) : expanded ? (
          <FolderOpen size={14} />
        ) : (
          <Folder size={14} />
        )}
        <span className="cla-thread-title" title={label}>
          {label}
        </span>
        <span className="cla-proj-count">{count}</span>
      </div>
      {expanded && grouped
        ? BUCKET_ORDER.map((bucket) => {
            const bucketThreadsList = grouped[bucket]
            if (bucketThreadsList.length === 0) return null
            return (
              <div key={bucket} className="cla-bucket">
                <div className="cla-bucket-label">{BUCKET_LABEL[bucket]}</div>
                {bucketThreadsList.map((t) => (
                  <ThreadRow
                    key={t.id}
                    conversation={t}
                    active={activeConversationId === t.id}
                    onSelect={() => {
                      onSelectProject(isInbox ? inboxProjectId : groupId)
                      onSelectConversation(t.id)
                    }}
                    onUpdated={onThreadUpdated}
                  />
                ))}
                {bucket === 'pinned' ? (
                  <div className="cla-pinned-divider" />
                ) : null}
              </div>
            )
          })
        : null}
    </div>
  )
}
