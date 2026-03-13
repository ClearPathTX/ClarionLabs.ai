import { describe, it, expect } from 'vitest'
import { render } from '@testing-library/react'
import { Skeleton, TableSkeleton, CardGridSkeleton, StatsSkeleton } from '../Skeleton'

describe('Skeleton', () => {
  it('renders with animate-pulse class', () => {
    const { container } = render(<Skeleton />)
    expect(container.firstChild).toHaveClass('animate-pulse')
  })

  it('merges custom className', () => {
    const { container } = render(<Skeleton className="h-4 w-32" />)
    const el = container.firstChild as HTMLElement
    expect(el.className).toContain('h-4')
    expect(el.className).toContain('w-32')
    expect(el.className).toContain('animate-pulse')
  })
})

describe('TableSkeleton', () => {
  it('renders default 5 rows', () => {
    const { container } = render(
      <table>
        <tbody>
          <TableSkeleton />
        </tbody>
      </table>
    )
    expect(container.querySelectorAll('tr')).toHaveLength(5)
  })

  it('renders custom row count', () => {
    const { container } = render(
      <table>
        <tbody>
          <TableSkeleton rows={3} />
        </tbody>
      </table>
    )
    expect(container.querySelectorAll('tr')).toHaveLength(3)
  })
})

describe('CardGridSkeleton', () => {
  it('renders default 6 cards', () => {
    const { container } = render(<CardGridSkeleton />)
    // Grid contains card skeletons
    const grid = container.firstChild as HTMLElement
    expect(grid.children).toHaveLength(6)
  })

  it('renders custom count', () => {
    const { container } = render(<CardGridSkeleton count={3} />)
    const grid = container.firstChild as HTMLElement
    expect(grid.children).toHaveLength(3)
  })
})

describe('StatsSkeleton', () => {
  it('renders 4 stat cards', () => {
    const { container } = render(<StatsSkeleton />)
    const grid = container.firstChild as HTMLElement
    expect(grid.children).toHaveLength(4)
  })
})
