import { describe, it, expect, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Input } from '../Input'

describe('Input', () => {
  it('renders an input element', () => {
    render(<Input name="test" />)
    expect(screen.getByRole('textbox')).toBeInTheDocument()
  })

  it('renders label when provided', () => {
    render(<Input label="Email" id="email" name="email" />)
    expect(screen.getByText('Email')).toBeInTheDocument()
    // label htmlFor connects to input id
    expect(screen.getByLabelText('Email')).toBeInTheDocument()
  })

  it('does not render label when not provided', () => {
    render(<Input name="test" placeholder="type here" />)
    expect(screen.queryByRole('label')).not.toBeInTheDocument()
  })

  it('displays error message with alert role', () => {
    render(<Input error="This field is required" name="test" />)
    expect(screen.getByRole('alert')).toHaveTextContent('This field is required')
  })

  it('shows helper text when no error', () => {
    render(<Input helperText="Enter your email" name="test" />)
    expect(screen.getByText('Enter your email')).toBeInTheDocument()
  })

  it('hides helper text when error is present', () => {
    render(<Input helperText="Helper" error="Error" name="test" />)
    expect(screen.queryByText('Helper')).not.toBeInTheDocument()
    expect(screen.getByText('Error')).toBeInTheDocument()
  })

  it('applies error border class when error exists', () => {
    render(<Input error="Error" name="test" />)
    expect(screen.getByRole('textbox').className).toContain('border-red-500')
  })

  it('handles user typing', async () => {
    const user = userEvent.setup()
    const handleChange = vi.fn()

    render(<Input name="test" onChange={handleChange} />)
    await user.type(screen.getByRole('textbox'), 'hello')

    expect(handleChange).toHaveBeenCalledTimes(5) // one per character
  })

  it('supports password type', () => {
    render(<Input type="password" name="pass" />)
    const input = document.querySelector('input[type="password"]')
    expect(input).toBeInTheDocument()
  })

  it('forwards ref', () => {
    const ref = { current: null as HTMLInputElement | null }
    render(<Input ref={ref} name="test" />)
    expect(ref.current).toBeInstanceOf(HTMLInputElement)
  })

  it('passes placeholder through', () => {
    render(<Input placeholder="you@example.com" name="email" />)
    expect(screen.getByPlaceholderText('you@example.com')).toBeInTheDocument()
  })
})
