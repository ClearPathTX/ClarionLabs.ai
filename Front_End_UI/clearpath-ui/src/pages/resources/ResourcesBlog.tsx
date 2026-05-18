import { ResourcesPlaceholder } from './ResourcesPlaceholder'

/* ============================================================
 * /resources/blog — placeholder shell.
 * ------------------------------------------------------------
 * Reserves the URL while we write the first batch of posts.
 * ============================================================ */
export const ResourcesBlog = () => (
  <ResourcesPlaceholder
    num="01"
    kicker="Blog"
    headline="Notes from"
    headlineEm="the field."
    lede="We're writing about what we learn running marketing for behavioral-health operators — call-as-conversion math, the 14-day decision window, what actually moves cost-per-admit. First posts go up shortly."
    ctaLabel="Notify me when posts ship"
  />
)
export default ResourcesBlog
