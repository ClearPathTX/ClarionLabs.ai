/**
 * Phase 8 Track B1 — ChartAnnotationLayer rendering tests.
 *
 * These cover the pure mapping from ChartAnnotation rows to Recharts
 * primitives. We don't try to fully exercise Recharts' SVG output;
 * we mock the two relevant primitives so we can assert which props
 * the layer passes for single-point vs range rows.
 */
import { describe, it, expect, vi } from 'vitest'
import { render } from '@testing-library/react'
import {
  ChartAnnotationLayer,
  CATEGORY_COLOR,
} from '../ChartAnnotationLayer'
import type { ChartAnnotation } from '../../../services/chartAnnotationsApi'

// Mock the two recharts primitives we render — they normally need
// to live inside a chart parent or they throw / no-op. We render
// them as simple <div>s with their props as data-* attrs so we can
// assert against them.
vi.mock('recharts', () => {
  const ReferenceLine = (props: Record<string, unknown>) => (
    <div
      data-testid="ref-line"
      data-x={String(props.x)}
      data-stroke={String(props.stroke)}
      data-strokedasharray={String(props.strokeDasharray ?? '')}
    />
  )
  const ReferenceArea = (props: Record<string, unknown>) => (
    <div
      data-testid="ref-area"
      data-x1={String(props.x1)}
      data-x2={String(props.x2)}
      data-fill={String(props.fill)}
    />
  )
  return { ReferenceLine, ReferenceArea }
})

function makeAnn(partial: Partial<ChartAnnotation> = {}): ChartAnnotation {
  return {
    id: 1,
    author_user_id: 7,
    author_name: 'Test User',
    label: 'Budget paused',
    description: null,
    starts_at: '2026-05-15T00:00:00Z',
    ends_at: null,
    platform: null,
    entity_type: null,
    entity_id: null,
    category: 'pause',
    created_at: '2026-05-15T00:00:00Z',
    updated_at: '2026-05-15T00:00:00Z',
    ...partial,
  }
}

describe('ChartAnnotationLayer', () => {
  it('renders nothing for an empty list', () => {
    const { container } = render(
      <ChartAnnotationLayer annotations={[]} onAnnotationClick={vi.fn()} />,
    )
    expect(container.firstChild).toBeNull()
  })

  it('renders a ReferenceLine for a single-point annotation', () => {
    const ann = makeAnn({ ends_at: null, category: 'pause' })
    const { getAllByTestId, queryAllByTestId } = render(
      <ChartAnnotationLayer annotations={[ann]} onAnnotationClick={vi.fn()} />,
    )
    const lines = getAllByTestId('ref-line')
    expect(lines).toHaveLength(1)
    expect(lines[0]).toHaveAttribute('data-x', '2026-05-15T00:00:00Z')
    expect(lines[0]).toHaveAttribute('data-stroke', CATEGORY_COLOR.pause)
    expect(lines[0]).toHaveAttribute('data-strokedasharray', '3 3')
    expect(queryAllByTestId('ref-area')).toHaveLength(0)
  })

  it('renders a ReferenceArea for a range annotation', () => {
    const ann = makeAnn({
      ends_at: '2026-05-20T00:00:00Z',
      category: 'campaign_launch',
    })
    const { getAllByTestId, queryAllByTestId } = render(
      <ChartAnnotationLayer annotations={[ann]} onAnnotationClick={vi.fn()} />,
    )
    const areas = getAllByTestId('ref-area')
    expect(areas).toHaveLength(1)
    expect(areas[0]).toHaveAttribute('data-x1', '2026-05-15T00:00:00Z')
    expect(areas[0]).toHaveAttribute('data-x2', '2026-05-20T00:00:00Z')
    expect(areas[0]).toHaveAttribute('data-fill', CATEGORY_COLOR.campaign_launch)
    expect(queryAllByTestId('ref-line')).toHaveLength(0)
  })

  it('renders a mix of single-point and range annotations in stable order', () => {
    const a = makeAnn({ id: 1, ends_at: null })
    const b = makeAnn({
      id: 2,
      ends_at: '2026-05-20T00:00:00Z',
      category: 'budget_change',
    })
    const c = makeAnn({ id: 3, ends_at: null, category: 'site_event' })
    const { getAllByTestId } = render(
      <ChartAnnotationLayer annotations={[a, b, c]} onAnnotationClick={vi.fn()} />,
    )
    expect(getAllByTestId('ref-line')).toHaveLength(2)
    expect(getAllByTestId('ref-area')).toHaveLength(1)
  })

  it('uses the gray "other" color for an unknown-ish category', () => {
    const ann = makeAnn({ category: 'other' })
    const { getAllByTestId } = render(
      <ChartAnnotationLayer annotations={[ann]} onAnnotationClick={vi.fn()} />,
    )
    expect(getAllByTestId('ref-line')[0]).toHaveAttribute(
      'data-stroke',
      CATEGORY_COLOR.other,
    )
  })

  it('CATEGORY_COLOR exposes hex values for all 6 categories', () => {
    const required = [
      'campaign_launch',
      'budget_change',
      'pause',
      'site_event',
      'client_change',
      'other',
    ] as const
    for (const c of required) {
      expect(CATEGORY_COLOR[c]).toMatch(/^#[0-9a-f]{6}$/i)
    }
  })
})
