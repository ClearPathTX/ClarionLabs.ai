import { describe, it, expect } from 'vitest'
import { bucketThreads } from '../grouping'
import { type Conversation } from '../../../../services/conversationApi'

const conv = (overrides: Partial<Conversation>): Conversation => ({
  id: 1,
  title: 't',
  is_pinned: false,
  is_archived: false,
  tags: [],
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
  message_count: 0,
  ...overrides,
})

// Fixed "now" — May 3, 2026 at 12:00:00 local time.
// Using local-time constructor so this is deterministic regardless of TZ.
const NOW = new Date(2026, 4, 3, 12, 0, 0, 0)

/** Build a Date offset from NOW by N minutes. */
function minutesAgo(n: number): Date {
  return new Date(NOW.getTime() - n * 60 * 1000)
}

/** Build a local-time Date relative to NOW. */
function localDate(
  daysAgo: number,
  hour: number,
  minute = 0
): Date {
  const d = new Date(NOW)
  d.setDate(d.getDate() - daysAgo)
  d.setHours(hour, minute, 0, 0)
  return d
}

describe('bucketThreads', () => {
  it('places a pinned-but-old thread in pinned, not earlier', () => {
    const t = conv({
      id: 100,
      is_pinned: true,
      // 30 days ago — would otherwise be 'earlier'
      updated_at: localDate(30, 9).toISOString(),
    })
    const out = bucketThreads([t], NOW)
    expect(out.pinned.map((x) => x.id)).toEqual([100])
    expect(out.earlier).toEqual([])
    expect(out.this_week).toEqual([])
    expect(out.yesterday).toEqual([])
    expect(out.today).toEqual([])
  })

  it('places a thread updated 30 minutes ago in today', () => {
    const t = conv({
      id: 1,
      updated_at: minutesAgo(30).toISOString(),
    })
    const out = bucketThreads([t], NOW)
    expect(out.today.map((x) => x.id)).toEqual([1])
    expect(out.yesterday).toEqual([])
  })

  it('places a thread updated yesterday at 11pm in yesterday', () => {
    // 11pm yesterday local — this is > 24h ago from noon today,
    // but should still bucket as yesterday because it's the prior calendar day.
    const t = conv({
      id: 2,
      updated_at: localDate(1, 23, 0).toISOString(),
    })
    const out = bucketThreads([t], NOW)
    expect(out.yesterday.map((x) => x.id)).toEqual([2])
    expect(out.today).toEqual([])
    expect(out.this_week).toEqual([])
  })

  it('places a thread updated 5 days ago in this_week', () => {
    const t = conv({
      id: 3,
      updated_at: localDate(5, 14).toISOString(),
    })
    const out = bucketThreads([t], NOW)
    expect(out.this_week.map((x) => x.id)).toEqual([3])
    expect(out.earlier).toEqual([])
  })

  it('places a thread updated 8 days ago in earlier', () => {
    const t = conv({
      id: 4,
      updated_at: localDate(8, 14).toISOString(),
    })
    const out = bucketThreads([t], NOW)
    expect(out.earlier.map((x) => x.id)).toEqual([4])
    expect(out.this_week).toEqual([])
  })

  it('sorts each non-empty bucket by updated_at desc', () => {
    const threads: Conversation[] = [
      // pinned (out-of-order)
      conv({ id: 10, is_pinned: true, updated_at: localDate(2, 8).toISOString() }),
      conv({ id: 11, is_pinned: true, updated_at: minutesAgo(5).toISOString() }),
      conv({ id: 12, is_pinned: true, updated_at: localDate(10, 8).toISOString() }),

      // today (out-of-order)
      conv({ id: 20, updated_at: minutesAgo(120).toISOString() }),
      conv({ id: 21, updated_at: minutesAgo(10).toISOString() }),
      conv({ id: 22, updated_at: minutesAgo(60).toISOString() }),

      // yesterday
      conv({ id: 30, updated_at: localDate(1, 8).toISOString() }),
      conv({ id: 31, updated_at: localDate(1, 22).toISOString() }),

      // this_week
      conv({ id: 40, updated_at: localDate(5, 9).toISOString() }),
      conv({ id: 41, updated_at: localDate(3, 9).toISOString() }),

      // earlier
      conv({ id: 50, updated_at: localDate(20, 9).toISOString() }),
      conv({ id: 51, updated_at: localDate(10, 9).toISOString() }),
    ]
    const out = bucketThreads(threads, NOW)
    expect(out.pinned.map((x) => x.id)).toEqual([11, 10, 12])
    expect(out.today.map((x) => x.id)).toEqual([21, 22, 20])
    expect(out.yesterday.map((x) => x.id)).toEqual([31, 30])
    expect(out.this_week.map((x) => x.id)).toEqual([41, 40])
    expect(out.earlier.map((x) => x.id)).toEqual([51, 50])
  })
})
