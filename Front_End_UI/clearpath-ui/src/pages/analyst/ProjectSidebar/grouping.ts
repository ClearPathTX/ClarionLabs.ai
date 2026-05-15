import { type Conversation } from '../../../services/conversationApi'

export type DateBucket = 'pinned' | 'today' | 'yesterday' | 'this_week' | 'earlier'

export const BUCKET_ORDER: DateBucket[] = ['pinned', 'today', 'yesterday', 'this_week', 'earlier']

export const BUCKET_LABEL: Record<DateBucket, string> = {
  pinned: 'Pinned',
  today: 'Today',
  yesterday: 'Yesterday',
  this_week: 'This Week',
  earlier: 'Earlier',
}

function startOfDay(d: Date): Date {
  const x = new Date(d)
  x.setHours(0, 0, 0, 0)
  return x
}

/**
 * Bucket threads by pinned status + recency of `updated_at`.
 * Pinned threads always go to the `pinned` bucket regardless of date.
 * Date math is local-time, using `now` (overridable for tests).
 */
export function bucketThreads(
  threads: Conversation[],
  now: Date = new Date()
): Record<DateBucket, Conversation[]> {
  const today = startOfDay(now)
  const yesterday = new Date(today)
  yesterday.setDate(today.getDate() - 1)
  const weekStart = new Date(today)
  weekStart.setDate(today.getDate() - 6) // last 7 days inclusive of today

  const buckets: Record<DateBucket, Conversation[]> = {
    pinned: [],
    today: [],
    yesterday: [],
    this_week: [],
    earlier: [],
  }

  for (const t of threads) {
    if (t.is_pinned) {
      buckets.pinned.push(t)
      continue
    }
    const ts = new Date(t.updated_at)
    if (ts >= today) {
      buckets.today.push(t)
    } else if (ts >= yesterday) {
      buckets.yesterday.push(t)
    } else if (ts >= weekStart) {
      buckets.this_week.push(t)
    } else {
      buckets.earlier.push(t)
    }
  }

  // Within each bucket, sort by updated_at desc (server already does this, but
  // local pin/rename optimistic updates may shuffle the array).
  for (const key of BUCKET_ORDER) {
    buckets[key].sort(
      (a, b) => new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime()
    )
  }

  return buckets
}
