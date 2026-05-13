import { useEffect, useImperativeHandle, useRef, useState, forwardRef } from 'react'
import {
  Library,
  Pencil,
  PanelRightClose,
  PanelRightOpen,
} from 'lucide-react'
import {
  projectsApi,
  type Project,
  type PinnedArtifact,
  type RecurringTopic,
  type DataSourceHealthStatus,
} from '../../services/projectsApi'
import { PinnedArtifactsSection } from './KnowledgePanel/PinnedArtifactsSection'
import { RecurringTopicsSection } from './KnowledgePanel/RecurringTopicsSection'
import { DataSourceHealthSection } from './KnowledgePanel/DataSourceHealthSection'
import { AnnotationsSection } from './KnowledgePanel/AnnotationsSection'
import { authApi } from '../../services/authApi'

interface KnowledgeCanvasProps {
  project: Project | null
  refreshToken?: number
  onProjectUpdated?: (project: Project) => void
  /** Mirror of ProjectSidebar's collapsed contract — owner state lives in
   *  AnalystV3 and persists per-user via localStorage. */
  collapsed?: boolean
  onToggleCollapsed?: () => void
  /** Recurring-topic click → seeds the analyst composer with a "Tell me
   *  more about ${topic}" query (stays in current thread). */
  onRecurringTopicClick?: (topic: RecurringTopic) => void
  /** Phase 5 Track C2 — separate "Open new thread" affordance click.
   *  Resolves the prior thread most semantically related to the topic
   *  and spawns a NEW conversation grounded in it. Falls back to
   *  onRecurringTopicClick semantics when no good match. */
  onRecurringTopicOpenNewThread?: (topic: RecurringTopic) => void
}

export interface KnowledgeCanvasHandle {
  /** Ensure the right rail is uncollapsed AND scroll the most recently
   *  pinned artifact into view. Called from the pin-toast "View" action. */
  expandAndFocusPinned: () => void
}

export const KnowledgeCanvas = forwardRef<KnowledgeCanvasHandle, KnowledgeCanvasProps>(
  function KnowledgeCanvas(
    {
      project,
      refreshToken,
      onProjectUpdated,
      collapsed = false,
      onToggleCollapsed,
      onRecurringTopicClick,
      onRecurringTopicOpenNewThread,
    },
    ref
  ) {
    const [artifacts, setArtifacts] = useState<PinnedArtifact[]>([])
    const [recurringTopics, setRecurringTopics] = useState<RecurringTopic[]>([])
    const [sourceHealth, setSourceHealth] = useState<
      Record<string, DataSourceHealthStatus>
    >({})
    const [editing, setEditing] = useState(false)
    const [contextDraft, setContextDraft] = useState('')
    const [saving, setSaving] = useState(false)
    const [refreshingId, setRefreshingId] = useState<number | null>(null)
    const [refreshError, setRefreshError] = useState<string | null>(null)
    // Brief "just refreshed" visual confirmation so the user has feedback
    // even when the underlying numbers haven't moved. Cleared after ~2s.
    const [recentlyRefreshedId, setRecentlyRefreshedId] = useState<number | null>(null)

    const pinnedSectionRef = useRef<HTMLDivElement | null>(null)
    const aside1Ref = useRef<HTMLElement | null>(null)
    const aside2Ref = useRef<HTMLElement | null>(null)

    // Single composite fetch backs all three sections. Re-runs when
    // refreshToken changes (after pin/unpin) or when the active project
    // switches.
    useEffect(() => {
      if (!project) {
        setArtifacts([])
        setRecurringTopics([])
        setSourceHealth({})
        return
      }
      let cancelled = false
      projectsApi
        .getKnowledgePanel(project.id)
        .then((data) => {
          if (cancelled) return
          setArtifacts(data.pinned_artifacts)
          setRecurringTopics(data.recurring_topics)
          setSourceHealth(data.data_source_health || {})
        })
        .catch((err) => {
          // eslint-disable-next-line no-console
          console.error('Knowledge panel load failed:', err)
        })
      return () => {
        cancelled = true
      }
    }, [project?.id, refreshToken])

    useImperativeHandle(
      ref,
      () => ({
        expandAndFocusPinned: () => {
          // First ensure the rail is open. The owner state (canvasCollapsed)
          // lives in AnalystV3, so we toggle through the prop callback. We
          // only call it when actually collapsed — toggling an open rail
          // would close it, which is the opposite of "View".
          if (collapsed && onToggleCollapsed) {
            onToggleCollapsed()
          }
          // Then schedule a scroll on the next paint so the section actually
          // exists in the DOM (when uncollapsing the aside swap is sync but
          // ref attachment isn't).
          requestAnimationFrame(() => {
            pinnedSectionRef.current?.scrollIntoView({
              behavior: 'smooth',
              block: 'start',
            })
          })
        },
      }),
      [collapsed, onToggleCollapsed]
    )

    const handleEditOpen = () => {
      setContextDraft(project?.context_instructions ?? '')
      setEditing(true)
    }

    const handleEditSave = async () => {
      if (!project) return
      setSaving(true)
      try {
        const updated = await projectsApi.update(project.id, {
          context_instructions: contextDraft,
        })
        onProjectUpdated?.(updated)
        setEditing(false)
      } catch (err) {
        // eslint-disable-next-line no-console
        console.error('Save context failed:', err)
      } finally {
        setSaving(false)
      }
    }

    const handleUnpin = async (artifactId: number) => {
      if (!project) return
      try {
        await projectsApi.unpinArtifact(project.id, artifactId)
        setArtifacts((prev) => prev.filter((a) => a.id !== artifactId))
      } catch (err) {
        // eslint-disable-next-line no-console
        console.error('Unpin failed:', err)
      }
    }

    const handleRefresh = async (artifactId: number) => {
      if (!project) {
        // eslint-disable-next-line no-console
        console.warn('[refresh] aborted: no active project')
        return
      }
      // Allow a click even if another refresh is in flight — let the user
      // recover from a stuck state instead of silently ignoring the click.
      // The button itself is `disabled={isRefreshing}` so the only path
      // here with refreshingId !== null is a recovered/stuck state.
      setRefreshingId(artifactId)
      setRefreshError(null)
      try {
        const updated = await projectsApi.refreshArtifact(project.id, artifactId)
        setArtifacts((prev) => prev.map((a) => (a.id === artifactId ? updated : a)))
        setRecentlyRefreshedId(artifactId)
        setTimeout(() => setRecentlyRefreshedId(null), 2000)
      } catch (err) {
        const msg = err instanceof Error ? err.message : 'Refresh failed.'
        // eslint-disable-next-line no-console
        console.error('[refresh] artifact', artifactId, 'failed:', err)
        setRefreshError(msg)
        setTimeout(() => setRefreshError(null), 4500)
      } finally {
        setRefreshingId(null)
      }
    }

    // Mini-rail render path: when the canvas is collapsed, show only the
    // expand toggle. Pinned artifacts and connected-source health are
    // out-of-flow until the user re-expands.
    if (collapsed) {
      return (
        <aside ref={aside1Ref} className="cla-canvas cla-canvas-collapsed">
          <button
            type="button"
            className="cla-rail-toggle"
            onClick={onToggleCollapsed}
            aria-label="Expand knowledge panel"
            title="Expand knowledge panel"
          >
            <PanelRightOpen size={16} />
          </button>
          <button
            type="button"
            className="cla-rail-action"
            aria-label="Knowledge panel"
            title="Knowledge"
            onClick={onToggleCollapsed}
          >
            <Library size={16} />
          </button>
        </aside>
      )
    }

    if (!project) {
      return (
        <aside ref={aside2Ref} className="cla-canvas">
          <div className="cla-knowledge-head">
            <h3>
              <span className="cla-canvas-title-icon">
                <Library size={12} />
              </span>
              Knowledge
            </h3>
            <button
              type="button"
              className="cla-iconbtn"
              onClick={onToggleCollapsed}
              aria-label="Collapse knowledge panel"
              title="Collapse knowledge panel"
              style={{ marginLeft: 'auto' }}
            >
              <PanelRightClose size={14} />
            </button>
          </div>
          <div className="cla-canvas-body">
            <div
              style={{
                padding: 28,
                textAlign: 'center',
                color: 'var(--ink-mute)',
                fontSize: 13,
                lineHeight: 1.5,
              }}
            >
              Select a project to see its context, pinned artifacts, and
              connected sources.
            </div>

            {/* Annotations are ORG-scoped (not project-scoped) so they
                belong here even when no project is selected. Without
                this surface, the only way to find an annotation was to
                re-open the chart it was attached to. */}
            <AnnotationsSection
              currentUserId={(() => {
                const raw = authApi.getUser()?.id
                if (raw == null) return null
                const n = typeof raw === 'number' ? raw : Number(raw)
                return Number.isFinite(n) ? n : null
              })()}
              refreshToken={refreshToken}
            />
          </div>
        </aside>
      )
    }

    return (
      <aside className="cla-canvas">
        <div className="cla-knowledge-head">
          <h3>
            <span className="cla-canvas-title-icon">
              <Library size={12} />
            </span>
            Knowledge
            <small> · {project.name}</small>
          </h3>
          <button
            type="button"
            className="cla-iconbtn"
            onClick={onToggleCollapsed}
            aria-label="Collapse knowledge panel"
            title="Collapse knowledge panel"
          >
            <PanelRightClose size={14} />
          </button>
        </div>

        <div className="cla-canvas-body">
          <div className="cla-know-section">
            <div className="cla-know-section-label">
              Project context
              <span className="cla-know-section-count">applied to every thread</span>
            </div>
            <div className="cla-know-context">
              {editing ? (
                <>
                  <textarea
                    autoFocus
                    value={contextDraft}
                    onChange={(e) => setContextDraft(e.target.value)}
                    placeholder="E.g. Focus on CPL under $150, weight Meta view-through 50%, flag creative fatigue past freq 3.5."
                  />
                  <div className="cla-know-context-edit">
                    <button
                      type="button"
                      className="cla-actbtn cla-actbtn-primary"
                      onClick={handleEditSave}
                      disabled={saving}
                    >
                      {saving ? 'Saving…' : 'Save'}
                    </button>
                    <button
                      type="button"
                      className="cla-actbtn"
                      onClick={() => setEditing(false)}
                      disabled={saving}
                    >
                      Cancel
                    </button>
                  </div>
                </>
              ) : (
                <>
                  <p>
                    {project.context_instructions ? (
                      project.context_instructions
                    ) : (
                      <span style={{ color: 'var(--ink-mute)' }}>
                        No project context yet. Add it here and Clarion will apply it
                        to every thread in this project.
                      </span>
                    )}
                  </p>
                  <div className="cla-know-context-edit">
                    <button type="button" className="cla-actbtn" onClick={handleEditOpen}>
                      <Pencil size={11} /> Edit context
                    </button>
                  </div>
                </>
              )}
            </div>
          </div>

          <PinnedArtifactsSection
            artifacts={artifacts}
            onRefresh={handleRefresh}
            onUnpin={handleUnpin}
            refreshingId={refreshingId}
            refreshError={refreshError}
            recentlyRefreshedId={recentlyRefreshedId}
            scrollAnchor={pinnedSectionRef}
            projectId={project.id}
            projectName={project.name}
          />

          <RecurringTopicsSection
            topics={recurringTopics}
            onTopicClick={onRecurringTopicClick}
            onOpenNewThread={onRecurringTopicOpenNewThread}
          />

          <AnnotationsSection
            currentUserId={(() => {
              // User.id is `number | string` in the auth model;
              // annotations carry `author_user_id: number`. Coerce
              // to a number for comparison, defaulting to null when
              // unavailable or unparseable.
              const raw = authApi.getUser()?.id
              if (raw == null) return null
              const n = typeof raw === 'number' ? raw : Number(raw)
              return Number.isFinite(n) ? n : null
            })()}
            refreshToken={refreshToken}
          />

          <DataSourceHealthSection health={sourceHealth} />
        </div>
      </aside>
    )
  }
)
