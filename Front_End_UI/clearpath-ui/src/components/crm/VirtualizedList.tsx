/**
 * VirtualizedList — renders only visible rows for massive datasets (e.g. Flagler 1.8M leads).
 *
 * Uses a simple windowed rendering approach (no external dependency).
 * Renders rows within the visible viewport + overscan buffer.
 */
import React, { useRef, useState, useEffect, useCallback } from 'react'

interface VirtualizedListProps<T> {
  items: T[]
  rowHeight: number
  overscan?: number
  containerClassName?: string
  renderRow: (item: T, index: number) => React.ReactNode
  getKey: (item: T, index: number) => string | number
  emptyState?: React.ReactNode
  headerHeight?: number
}

export function VirtualizedList<T>({
  items,
  rowHeight,
  overscan = 10,
  containerClassName = '',
  renderRow,
  getKey,
  emptyState,
  headerHeight = 0,
}: VirtualizedListProps<T>) {
  const containerRef = useRef<HTMLDivElement>(null)
  const [scrollTop, setScrollTop] = useState(0)
  const [containerHeight, setContainerHeight] = useState(600)

  // Measure container
  useEffect(() => {
    const el = containerRef.current
    if (!el) return
    const observer = new ResizeObserver(([entry]) => {
      setContainerHeight(entry.contentRect.height)
    })
    observer.observe(el)
    setContainerHeight(el.clientHeight)
    return () => observer.disconnect()
  }, [])

  const handleScroll = useCallback(() => {
    if (containerRef.current) {
      setScrollTop(containerRef.current.scrollTop)
    }
  }, [])

  if (items.length === 0) {
    return <>{emptyState || null}</>
  }

  const totalHeight = items.length * rowHeight
  const startIdx = Math.max(0, Math.floor((scrollTop - headerHeight) / rowHeight) - overscan)
  const visibleCount = Math.ceil(containerHeight / rowHeight) + 2 * overscan
  const endIdx = Math.min(items.length, startIdx + visibleCount)

  const visibleItems = items.slice(startIdx, endIdx)
  const offsetY = startIdx * rowHeight

  return (
    <div
      ref={containerRef}
      onScroll={handleScroll}
      className={`overflow-auto ${containerClassName}`}
    >
      <div style={{ height: totalHeight + headerHeight, position: 'relative' }}>
        <div
          style={{
            position: 'absolute',
            top: offsetY + headerHeight,
            left: 0,
            right: 0,
          }}
        >
          {visibleItems.map((item, i) => (
            <div key={getKey(item, startIdx + i)} style={{ height: rowHeight }}>
              {renderRow(item, startIdx + i)}
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}

/**
 * Lightweight hook for infinite scroll / load-more patterns.
 * Triggers `onLoadMore` when the user scrolls near the bottom.
 */
export function useInfiniteScroll(
  containerRef: React.RefObject<HTMLElement | null>,
  onLoadMore: () => void,
  { threshold = 200, enabled = true }: { threshold?: number; enabled?: boolean } = {},
) {
  useEffect(() => {
    const el = containerRef.current
    if (!el || !enabled) return

    const handler = () => {
      const { scrollTop, scrollHeight, clientHeight } = el
      if (scrollHeight - scrollTop - clientHeight < threshold) {
        onLoadMore()
      }
    }

    el.addEventListener('scroll', handler, { passive: true })
    return () => el.removeEventListener('scroll', handler)
  }, [containerRef, onLoadMore, threshold, enabled])
}
