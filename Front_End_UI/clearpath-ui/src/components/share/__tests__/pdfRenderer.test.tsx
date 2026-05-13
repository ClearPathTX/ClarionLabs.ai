import { describe, it, expect } from 'vitest'
import { renderMessagePdf, slugifyTitle } from '../pdfRenderer'
import type { MessagePart } from '../../../types/analystBlocks'

describe('slugifyTitle', () => {
  it('lower-cases and dash-separates', () => {
    expect(slugifyTitle('Q1 Spend Review!')).toBe('q1-spend-review')
  })
  it('falls back to "untitled" for empty strings', () => {
    expect(slugifyTitle('')).toBe('untitled')
    expect(slugifyTitle(null)).toBe('untitled')
    expect(slugifyTitle(undefined)).toBe('untitled')
  })
  it('truncates excessively long titles', () => {
    const long = 'a'.repeat(200)
    expect(slugifyTitle(long).length).toBeLessThanOrEqual(60)
  })
})

describe('renderMessagePdf — smoke', () => {
  it('returns a Blob for a minimal message', async () => {
    const parts: MessagePart[] = [
      { kind: 'text', text: '## Heading\n\nSpend was up 12% week over week.' },
    ]
    const blob = await renderMessagePdf({
      conversationTitle: 'Sample analysis',
      projectName: 'North America',
      createdAt: new Date('2026-01-15T12:00:00Z').toISOString(),
      parts,
    })
    expect(blob).toBeInstanceOf(Blob)
    expect(blob.size).toBeGreaterThan(0)
  })

  it('honors the includeBranding=false toggle without throwing', async () => {
    const blob = await renderMessagePdf(
      {
        conversationTitle: 'No-branding test',
        parts: [{ kind: 'text', text: 'Body text' }],
      },
      { includeBranding: false }
    )
    expect(blob).toBeInstanceOf(Blob)
    expect(blob.size).toBeGreaterThan(0)
  })

  it('handles a message with structured blocks', async () => {
    const parts: MessagePart[] = [
      { kind: 'text', text: 'Top-line analysis.' },
      {
        kind: 'block',
        block: {
          block_id: 'b1',
          block_type: 'recommendations',
          title: 'Optimization opportunities',
          // eslint-disable-next-line @typescript-eslint/no-explicit-any
          recommendations: [
            { title: 'Pause underperforming ad set', rationale: 'CAC > target' },
          ],
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        } as any,
      },
    ]
    const blob = await renderMessagePdf({
      conversationTitle: 'With blocks',
      parts,
    })
    expect(blob).toBeInstanceOf(Blob)
    expect(blob.size).toBeGreaterThan(0)
  })

  it('handles an empty parts list', async () => {
    const blob = await renderMessagePdf({
      conversationTitle: 'Empty',
      parts: [],
    })
    expect(blob).toBeInstanceOf(Blob)
  })
})
