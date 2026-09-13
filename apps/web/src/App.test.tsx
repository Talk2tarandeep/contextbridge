import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import App from './App'

describe('App', () => {
  it('renders the product name and tagline', () => {
    render(<App />)

    expect(screen.getByRole('heading', { level: 1, name: 'ContextBridge' })).toBeInTheDocument()
    expect(screen.getByText('Move your work, not your explanation.')).toBeInTheDocument()
  })

  it('shows the three core ideas', () => {
    render(<App />)

    for (const title of ['Structured context', 'Git-verified', 'Local-first']) {
      expect(screen.getByText(title)).toBeInTheDocument()
    }
  })

  it('does not offer the dashboard before it exists', () => {
    render(<App />)

    expect(screen.getByRole('button', { name: /dashboard arrives in phase 9/i })).toBeDisabled()
  })
})
