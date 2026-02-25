import { describe, it, expect } from 'vitest'
import { render, screen } from '@testing-library/react'
import { Card, CardHeader, CardTitle, CardDescription, CardContent } from '../Card'

describe('Card', () => {
  it('renders children', () => {
    render(<Card>Card Content</Card>)
    expect(screen.getByText('Card Content')).toBeInTheDocument()
  })

  it('applies selected style', () => {
    render(<Card selected>Selected</Card>)
    const el = screen.getByText('Selected')
    expect(el.className).toContain('border-primary-500')
  })

  it('applies error style', () => {
    render(<Card error>Error</Card>)
    const el = screen.getByText('Error')
    expect(el.className).toContain('border-red-500')
  })

  it('applies default border when not selected or error', () => {
    render(<Card>Normal</Card>)
    const el = screen.getByText('Normal')
    expect(el.className).toContain('border-navy-500')
  })

  it('merges custom className', () => {
    render(<Card className="my-card">Custom</Card>)
    expect(screen.getByText('Custom').className).toContain('my-card')
  })

  it('forwards ref', () => {
    const ref = { current: null as HTMLDivElement | null }
    render(<Card ref={ref}>Ref</Card>)
    expect(ref.current).toBeInstanceOf(HTMLDivElement)
  })
})

describe('Card subcomponents', () => {
  it('CardHeader renders with margin bottom', () => {
    render(<CardHeader data-testid="header">Header</CardHeader>)
    expect(screen.getByTestId('header').className).toContain('mb-4')
  })

  it('CardTitle renders as h3', () => {
    render(<CardTitle>Title</CardTitle>)
    expect(screen.getByRole('heading', { level: 3 })).toHaveTextContent('Title')
  })

  it('CardDescription renders paragraph', () => {
    render(<CardDescription>Desc</CardDescription>)
    expect(screen.getByText('Desc').tagName).toBe('P')
  })

  it('CardContent renders div', () => {
    render(<CardContent data-testid="content">Body</CardContent>)
    expect(screen.getByTestId('content')).toHaveTextContent('Body')
  })
})
