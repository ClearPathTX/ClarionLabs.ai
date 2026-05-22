import { ResourcesPlaceholder } from './ResourcesPlaceholder'

/* ============================================================
 * /resources/docs — placeholder shell.
 * ------------------------------------------------------------
 * Reserves the URL until we publish the in-product reference
 * documentation.
 * ============================================================ */
export const ResourcesDocs = () => (
  <ResourcesPlaceholder
    num="02"
    kicker="Docs"
    headline="Setup guides,"
    headlineEm="coming soon."
    lede="The product is the documentation today — Clarion walks you through every integration in the Settings → Connections flow. A public docs site lands when we've finished the bits worth publishing."
    ctaLabel="Need a setup hand?"
  />
)
export default ResourcesDocs
