import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import Landing from './Landing'

describe('Landing', () => {
  it('renders the product name and tagline', () => {
    render(<Landing />, { wrapper: MemoryRouter })

    expect(screen.getByRole('heading', { level: 1, name: 'ContextBridge' })).toBeInTheDocument()
    expect(screen.getByText('Move your work, not your explanation.')).toBeInTheDocument()
  })

  it('shows the three core ideas', () => {
    render(<Landing />, { wrapper: MemoryRouter })

    for (const title of ['Structured context', 'Git-verified', 'Local-first']) {
      expect(screen.getByText(title)).toBeInTheDocument()
    }
  })

  it('links to the dashboard', () => {
    render(<Landing />, { wrapper: MemoryRouter })

    expect(screen.getByRole('link', { name: /open dashboard/i })).toHaveAttribute('href', '/app/projects')
  })
})
