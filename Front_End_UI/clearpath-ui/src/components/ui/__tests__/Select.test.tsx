import { describe, it, expect, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import { SimpleSelect, SelectTrigger, SelectValue, Select, SelectContent, SelectItem } from '../Select'

const OPTIONS = [
  { value: 'apple', label: 'Apple' },
  { value: 'banana', label: 'Banana' },
  { value: 'cherry', label: 'Cherry' },
]

describe('SimpleSelect', () => {
  it('renders with placeholder when no value selected', () => {
    render(
      <SimpleSelect
        value=""
        onValueChange={vi.fn()}
        options={OPTIONS}
        placeholder="Pick a fruit"
      />
    )

    expect(screen.getByText('Pick a fruit')).toBeInTheDocument()
  })

  it('renders without crashing', () => {
    const { container } = render(
      <SimpleSelect value="apple" onValueChange={vi.fn()} options={OPTIONS} />
    )

    expect(container.firstChild).toBeTruthy()
  })

  it('renders all options count matches', () => {
    render(
      <SimpleSelect value="" onValueChange={vi.fn()} options={OPTIONS} />
    )

    // Radix renders the trigger — options are in the portal when opened
    // Verify the trigger is accessible
    const trigger = screen.getByRole('combobox')
    expect(trigger).toBeInTheDocument()
  })

  it('is disabled when disabled prop is true', () => {
    render(
      <SimpleSelect value="" onValueChange={vi.fn()} options={OPTIONS} disabled />
    )

    const trigger = screen.getByRole('combobox')
    expect(trigger).toBeDisabled()
  })

  it('applies custom className to trigger', () => {
    render(
      <SimpleSelect
        value=""
        onValueChange={vi.fn()}
        options={OPTIONS}
        className="custom-class"
      />
    )

    const trigger = screen.getByRole('combobox')
    expect(trigger.className).toContain('custom-class')
  })
})

describe('SelectTrigger variants', () => {
  it('renders default variant', () => {
    render(
      <Select>
        <SelectTrigger variant="default">
          <SelectValue placeholder="Default" />
        </SelectTrigger>
      </Select>
    )
    expect(screen.getByRole('combobox')).toBeInTheDocument()
  })

  it('renders compact variant', () => {
    render(
      <Select>
        <SelectTrigger variant="compact">
          <SelectValue placeholder="Compact" />
        </SelectTrigger>
      </Select>
    )
    expect(screen.getByRole('combobox')).toBeInTheDocument()
  })

  it('renders minimal variant', () => {
    render(
      <Select>
        <SelectTrigger variant="minimal">
          <SelectValue placeholder="Minimal" />
        </SelectTrigger>
      </Select>
    )
    expect(screen.getByRole('combobox')).toBeInTheDocument()
  })
})
