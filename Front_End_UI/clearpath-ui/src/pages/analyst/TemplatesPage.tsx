/**
 * TemplatesPage — Phase 7 / Phase D.
 *
 * This file used to host the buckets dashboard (Phase A). It's kept as a
 * thin re-export of the canonical three-pane workbench so the lazy import
 * in App.tsx — `lazy(() => import('./pages/analyst/TemplatesPage'))` —
 * continues to resolve a real component without churning route table.
 *
 * Anything importing `TemplatesPage` from this module gets the workbench.
 */
export {
  TemplatesWorkbench as TemplatesPage,
  default,
} from './TemplatesWorkbench'
