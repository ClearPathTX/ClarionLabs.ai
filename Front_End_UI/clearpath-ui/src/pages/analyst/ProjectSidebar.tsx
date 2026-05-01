import { useEffect, useState } from 'react'
import {
  Plus,
  Search,
  Folder,
  FolderOpen,
  Inbox,
  MoreHorizontal,
  PanelLeftClose,
  PanelLeftOpen,
} from 'lucide-react'
import { projectsApi, type Project } from '../../services/projectsApi'
import { conversationApi, type Conversation } from '../../services/conversationApi'

const INBOX_PROJECT_ID = 0 // sentinel for "no project" / uncategorized

interface ProjectSidebarProps {
  activeProjectId: number | null
  activeConversationId: number | null
  onSelectProject: (projectId: number | null) => void
  onSelectConversation: (conversationId: number | null) => void
  onNewThread: () => void
  /** Bump this to force the sidebar to reload threads after a rename/pin/etc. */
  refreshToken?: number
  /** When true, render the mini rail (icon-only). Owner of this state is
   *  AnalystV3, which persists it to localStorage. */
  collapsed?: boolean
  /** Toggles `collapsed`. Used by both the expand-rail button (when
   *  collapsed) and the close button in the sidebar header (when expanded). */
  onToggleCollapsed?: () => void
}

export function ProjectSidebar({
  activeProjectId,
  activeConversationId,
  onSelectProject,
  onSelectConversation,
  onNewThread,
  refreshToken,
  collapsed = false,
  onToggleCollapsed,
}: ProjectSidebarProps) {
  const [projects, setProjects] = useState<Project[]>([])
  const [threadsByProject, setThreadsByProject] = useState<Map<number, Conversation[]>>(
    new Map()
  )
  const [inboxThreads, setInboxThreads] = useState<Conversation[]>([])
  const [expanded, setExpanded] = useState<Set<number>>(new Set())
  const [inboxExpanded, setInboxExpanded] = useState(true)
  const [search, setSearch] = useState('')
  const [creating, setCreating] = useState(false)
  const [newName, setNewName] = useState('')

  // Load projects + threads.
  useEffect(() => {
    let cancelled = false
    const load = async () => {
      try {
        const [projs, allThreads] = await Promise.all([
          projectsApi.list(),
          conversationApi.getConversations({ limit: 100 }),
        ])
        if (cancelled) return

        setProjects(projs)

        const grouped = new Map<number, Conversation[]>()
        const uncategorized: Conversation[] = []
        for (const t of allThreads) {
          if (t.project_id == null) {
            uncategorized.push(t)
          } else {
            const arr = grouped.get(t.project_id) ?? []
            arr.push(t)
            grouped.set(t.project_id, arr)
          }
        }
        setThreadsByProject(grouped)
        setInboxThreads(uncategorized)

        // Auto-expand the active project.
        if (activeProjectId != null && activeProjectId !== INBOX_PROJECT_ID) {
          setExpanded((prev) => new Set(prev).add(activeProjectId))
        }
      } catch (err) {
        // eslint-disable-next-line no-console
        console.error('ProjectSidebar load failed:', err)
      }
    }
    load()
    return () => {
      cancelled = true
    }
  }, [refreshToken, activeProjectId])

  const toggleExpanded = (projectId: number) => {
    setExpanded((prev) => {
      const next = new Set(prev)
      if (next.has(projectId)) next.delete(projectId)
      else next.add(projectId)
      return next
    })
  }

  const handleCreate = async () => {
    const name = newName.trim()
    if (!name) return
    try {
      const created = await projectsApi.create({ name })
      setProjects((prev) => [...prev, created])
      setNewName('')
      setCreating(false)
      onSelectProject(created.id)
    } catch (err) {
      // eslint-disable-next-line no-console
      console.error('Project create failed:', err)
    }
  }

  const term = search.trim().toLowerCase()
  const matchProject = (p: Project) =>
    !term || p.name.toLowerCase().includes(term)
  const matchThread = (c: Conversation) =>
    !term || c.title.toLowerCase().includes(term)

  const visibleProjects = projects.filter(matchProject)

  // Mini-rail render path: when the sidebar is collapsed, show only the
  // expand toggle + a quick "New thread" button so the user retains the
  // critical actions without giving up horizontal space.
  if (collapsed) {
    return (
      <aside className="cla-sidebar cla-sidebar-collapsed">
        <button
          type="button"
          className="cla-rail-toggle"
          onClick={onToggleCollapsed}
          aria-label="Expand sidebar"
          title="Expand sidebar"
        >
          <PanelLeftOpen size={16} />
        </button>
        <button
          type="button"
          className="cla-rail-action"
          onClick={onNewThread}
          aria-label="New thread"
          title="New thread"
        >
          <Plus size={16} />
        </button>
      </aside>
    )
  }

  return (
    <aside className="cla-sidebar">
      <div className="cla-sb-head">
        <span className="cla-brand-sub">Threads</span>
        <button
          type="button"
          className="cla-iconbtn"
          onClick={onToggleCollapsed}
          aria-label="Collapse sidebar"
          title="Collapse sidebar"
          style={{ marginLeft: 'auto' }}
        >
          <PanelLeftClose size={14} />
        </button>
      </div>

      <button
        type="button"
        className="cla-newbtn"
        onClick={onNewThread}
      >
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 7 }}>
          <Plus size={13} /> New thread
        </span>
        <kbd>⌘N</kbd>
      </button>

      <div className="cla-sb-search">
        <Search size={12} />
        <input
          placeholder="Search projects & threads…"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      </div>

      <div className="cla-proj-tree">
        <div className="cla-sb-label">
          <span>Projects</span>
          <span className="cla-sb-label-count">{visibleProjects.length}</span>
        </div>

        {/* Inbox row first — the implicit project for uncategorized threads. */}
        <div className="cla-proj-group">
          <div
            className={`cla-proj-row ${activeProjectId === INBOX_PROJECT_ID ? 'active' : ''}`}
            onClick={() => {
              onSelectProject(INBOX_PROJECT_ID)
              setInboxExpanded((v) => !v)
            }}
          >
            <Inbox size={14} />
            Unsorted
            <span className="cla-proj-count">{inboxThreads.length}</span>
          </div>
          {inboxExpanded
            ? inboxThreads.filter(matchThread).map((t) => (
                <div
                  key={t.id}
                  className={`cla-proj-thread ${
                    activeConversationId === t.id ? 'active' : ''
                  }`}
                  onClick={() => {
                    onSelectProject(INBOX_PROJECT_ID)
                    onSelectConversation(t.id)
                  }}
                >
                  <span className="cla-dot" />
                  <span
                    style={{
                      flex: 1,
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                      whiteSpace: 'nowrap',
                    }}
                  >
                    {t.title}
                  </span>
                </div>
              ))
            : null}
        </div>

        {visibleProjects.map((p) => {
          const threads = threadsByProject.get(p.id) ?? []
          const isExpanded = expanded.has(p.id)
          const visibleThreads = threads.filter(matchThread)
          return (
            <div key={p.id} className="cla-proj-group">
              <div
                className={`cla-proj-row ${activeProjectId === p.id ? 'active' : ''}`}
                onClick={() => {
                  onSelectProject(p.id)
                  toggleExpanded(p.id)
                }}
              >
                {isExpanded ? <FolderOpen size={14} /> : <Folder size={14} />}
                <span
                  style={{
                    flex: 1,
                    overflow: 'hidden',
                    textOverflow: 'ellipsis',
                    whiteSpace: 'nowrap',
                  }}
                >
                  {p.name}
                </span>
                <span className="cla-proj-count">{p.thread_count}</span>
              </div>
              {isExpanded
                ? visibleThreads.map((t) => (
                    <div
                      key={t.id}
                      className={`cla-proj-thread ${
                        activeConversationId === t.id ? 'active' : ''
                      }`}
                      onClick={() => {
                        onSelectProject(p.id)
                        onSelectConversation(t.id)
                      }}
                    >
                      <span className="cla-dot" />
                      <span
                        style={{
                          flex: 1,
                          overflow: 'hidden',
                          textOverflow: 'ellipsis',
                          whiteSpace: 'nowrap',
                        }}
                      >
                        {t.title}
                      </span>
                    </div>
                  ))
                : null}
            </div>
          )
        })}

        {creating ? (
          <div
            style={{
              margin: '8px 6px 4px',
              padding: 8,
              borderRadius: 8,
              background: 'var(--canvas-2)',
              border: '1px solid var(--accent-line)',
              display: 'flex',
              gap: 6,
            }}
          >
            <input
              autoFocus
              placeholder="Project name"
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') handleCreate()
                if (e.key === 'Escape') {
                  setCreating(false)
                  setNewName('')
                }
              }}
              style={{
                flex: 1,
                background: 'transparent',
                border: 'none',
                outline: 'none',
                color: 'var(--ink)',
                fontFamily: "'Inter', sans-serif",
                fontSize: 12.5,
              }}
            />
            <button
              type="button"
              className="cla-actbtn cla-actbtn-primary"
              onClick={handleCreate}
              disabled={!newName.trim()}
            >
              Add
            </button>
          </div>
        ) : (
          <button
            type="button"
            className="cla-actbtn"
            style={{ margin: '8px 6px 4px', width: 'calc(100% - 12px)' }}
            onClick={() => setCreating(true)}
          >
            <Plus size={12} /> New project
          </button>
        )}
      </div>

      <div className="cla-sb-foot">
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
          <MoreHorizontal size={12} /> v3
        </span>
      </div>
    </aside>
  )
}

export { INBOX_PROJECT_ID }
