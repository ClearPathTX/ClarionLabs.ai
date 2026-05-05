/**
 * Drill dispatch context — Phase 5 Track A.
 *
 * Pure-presentational `<DrillableValue>` (in blocks/) needs to dispatch
 * a drill-down stream from anywhere in the block tree. Prop-drilling
 * through 10 block views + BlockDispatcher would be ugly and noisy, so
 * we put the dispatcher behind a React Context.
 *
 * `<DrillProvider>` is wrapped around `<ChatStream>` by AnalystV3, which
 * owns the actual `runStream` call. The provider receives the dispatcher
 * (a function that takes a DataPointer + a "mode" — value-click or
 * `?`-click) as a prop and exposes it via `useDrill()`.
 *
 * The dispatcher is responsible for:
 *   - For 'submit' mode: build a follow-up message text + fire runStream
 *     with `context_data_pointer` set, auto-submitting.
 *   - For 'seed' mode: pre-fill the composer with a draft message + the
 *     pointer stashed for the next manual submit. User edits + hits
 *     Enter to send.
 *
 * Track B2's CompareToButton reuses this same hook with a slightly
 * richer payload (sets `compare_to_date_range` on the pointer) — same
 * dispatcher, same context.
 */
import { createContext, useContext, type ReactNode } from 'react'
import type { DataPointer } from '../../types/analystBlocks'

export type DrillMode = 'submit' | 'seed'

export type DrillDispatcher = (pointer: DataPointer, mode: DrillMode) => void

const noopDispatcher: DrillDispatcher = () => {
  // No-op fallback when DrillableValue renders outside a DrillProvider
  // (e.g. in storybook / isolated tests). Safer than throwing.
}

const DrillContext = createContext<DrillDispatcher>(noopDispatcher)

export interface DrillProviderProps {
  onDrill: DrillDispatcher
  children: ReactNode
}

/** Wrap any subtree where DrillableValue children should be live. */
export function DrillProvider({ onDrill, children }: DrillProviderProps) {
  return <DrillContext.Provider value={onDrill}>{children}</DrillContext.Provider>
}

/** Read the current dispatcher. Returns a no-op if no provider is mounted. */
export function useDrill(): DrillDispatcher {
  return useContext(DrillContext)
}
