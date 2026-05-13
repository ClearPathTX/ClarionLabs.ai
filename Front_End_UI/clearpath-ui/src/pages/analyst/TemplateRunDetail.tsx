/**
 * TemplateRunDetail — back-compat redirect.
 *
 * The Phase D workbench is the canonical surface for run-detail views.
 * This component preserves the /analyst/template-runs/:id URL (used by
 * notifications, sidebar Recent Runs, and the AnalystV3 deep-link
 * handoff) by fetching the run once to learn its template_id, then
 * navigating into ?template_id=N&run_id=M on the workbench.
 *
 * The original run-detail body lives in
 * `./workbench/TemplateRunDetailPane`.
 */
export { TemplateRunDetailRedirect as TemplateRunDetail } from './workbench/TemplateRunDetailRedirect'
export { default } from './workbench/TemplateRunDetailRedirect'
