import { useEffect, useRef, useState } from 'react'
import {
  Plus,
  MoreHorizontal,
  PanelLeftClose,
  PanelLeftOpen,
} from 'lucide-react'
import { projectsApi, type Project } from '../../../services/projectsApi'
import { conversationApi, type Conversation } from '../../../services/conversationApi'
import { SidebarSearch, type SidebarSearchMode } from './SidebarSearch'
import { ProjectGroup } from './ProjectGroup'
import { SearchResultsPanel } from './SearchResultsPanel'
// AnomaliesSection was removed from the sidebar as part of the Phase 6
// fold-in (2026-05-12) — anomaly evidence now flows into Pulse's daily
// briefs and 7d/30d takeaways rather than a dedicated inbox surface.
// Keep the AnomaliesSection.tsx file around in case we ever revive the
// separate inbox; nothing imports it today.
import { TemplatesSection } from '../TemplatesSection'
import { RecentRunsSection } from '../RecentRunsSection'
import { WhatChangedCTA } from '../WhatChangedCTA'
import { NotesSearchDrawer } from '../../../components/notes/NotesSearchDrawer'

const INBOX_PROJECT_ID = 0 // sentinel for "no project" / uncategorized

interface ProjectSidebarProps {
  activeProjectId: number | null
  activeConversationId: number | null
  onSelectProject: (projectId: number | null) => void
  onSelectConversation: (conversationId: number | null, messageId?: number) => void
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
  const [searchMode, setSearchMode] = useState<SidebarSearchMode>('messages')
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

  // Guard against double-fire (Enter key while click is still pending,
  // StrictMode dev-mode double-mount races between the optimistic add
  // and the activeProjectId-triggered refetch).
  const creatingRef = useRef(false)
  const handleCreate = async () => {
    const name = newName.trim()
    if (!name || creatingRef.current) return
    creatingRef.current = true
    try {
      const created = await projectsApi.create({ name })
      // Dedupe by id — if a refetch already landed the project, append
      // would otherwise produce a phantom duplicate.
      setProjects((prev) =>
        prev.some((p) => p.id === created.id) ? prev : [...prev, created]
      )
      setNewName('')
      setCreating(false)
      onSelectProject(created.id)
    } catch (err) {
      // eslint-disable-next-line no-console
      console.error('Project create failed:', err)
    } finally {
      creatingRef.current = false
    }
  }

  // Optimistic update from a child (rename / pin toggle).
  const handleThreadUpdated = (updated: Conversation) => {
    setInboxThreads((prev) =>
      prev.map((t) => (t.id === updated.id ? updated : t))
    )
    setThreadsByProject((prev) => {
      const next = new Map(prev)
      for (const [pid, arr] of next.entries()) {
        if (arr.some((t) => t.id === updated.id)) {
          next.set(pid, arr.map((t) => (t.id === updated.id ? updated : t)))
        }
      }
      return next
    })
  }

  // Title-only client-side filter (kept as a fast pre-filter when typing).
  const term = search.trim().toLowerCase()
  const matchProject = (p: Project) =>
    !term || p.name.toLowerCase().includes(term)
  const matchThread = (c: Conversation) =>
    !term || c.title.toLowerCase().includes(term)

  const visibleProjects = projects.filter(matchProject)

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
        <TemplatesSection
          collapsed
          onExpand={onToggleCollapsed}
          refreshToken={refreshToken}
        />
        <WhatChangedCTA
          collapsed
          onExpand={onToggleCollapsed}
        />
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

      <button type="button" className="cla-newbtn" onClick={onNewThread}>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 7 }}>
          <Plus size={13} /> New thread
        </span>
        <kbd>⌘N</kbd>
      </button>

      <TemplatesSection refreshToken={refreshToken} />
      <RecentRunsSection refreshToken={refreshToken} />
      <WhatChangedCTA />

      <SidebarSearch
        query={search}
        onQueryChange={setSearch}
        mode={searchMode}
        onModeChange={setSearchMode}
      />

      {searchMode === 'notes' ? (
        // Phase 7 Track B4 — when the Notes tab is active the search query
        // routes through `<NotesSearchDrawer>` instead of the message FTS
        // panel. The drawer manages its own empty/loading/error states so
        // the project tree stays hidden whenever the Notes tab is selected.
        <NotesSearchDrawer
          query={search}
          projectId={
            activeProjectId != null && activeProjectId !== INBOX_PROJECT_ID
              ? activeProjectId
              : null
          }
          onSelectConversation={(cid, mid) => onSelectConversation(cid, mid)}
        />
      ) : term.length >= 2 ? (
        // Server-side message search supersedes the client-side title-only
        // filter once the user has typed enough characters. The project tree
        // is hidden entirely so results aren't competing for vertical space.
        <SearchResultsPanel
          query={term}
          onSelectConversation={(cid, mid) => onSelectConversation(cid, mid)}
        />
      ) : (
      <div className="cla-proj-tree">
        <div className="cla-sb-label">
          <span>Projects</span>
          <span className="cla-sb-label-count">{visibleProjects.length}</span>
        </div>

        {/* Inbox row first — the implicit project for uncategorized threads. */}
        <ProjectGroup
          project={null}
          threads={inboxThreads.filter(matchThread)}
          expanded={inboxExpanded}
          onToggleExpanded={() => setInboxExpanded((v) => !v)}
          activeProjectId={activeProjectId}
          activeConversationId={activeConversationId}
          onSelectProject={(id) => onSelectProject(id)}
          onSelectConversation={(id) => onSelectConversation(id)}
          onThreadUpdated={handleThreadUpdated}
          inboxProjectId={INBOX_PROJECT_ID}
        />

        {visibleProjects.map((p) => {
          const threads = threadsByProject.get(p.id) ?? []
          return (
            <ProjectGroup
              key={p.id}
              project={p}
              threads={threads.filter(matchThread)}
              expanded={expanded.has(p.id)}
              onToggleExpanded={() => toggleExpanded(p.id)}
              activeProjectId={activeProjectId}
              activeConversationId={activeConversationId}
              onSelectProject={(id) => onSelectProject(id)}
              onSelectConversation={(id) => onSelectConversation(id)}
              onThreadUpdated={handleThreadUpdated}
              inboxProjectId={INBOX_PROJECT_ID}
            />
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
      )}

      <div className="cla-sb-foot">
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
          <MoreHorizontal size={12} /> v3
        </span>
      </div>
    </aside>
  )
}

export { INBOX_PROJECT_ID }
