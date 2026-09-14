import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { ApiError } from '@/api/client'
import { ErrorState } from './ErrorState'

describe('ErrorState', () => {
  it('renders the API error message and request id', () => {
    const error = new ApiError('VALIDATION_ERROR', 'The title is required.', 'req_abc123', {}, 422)

    render(<ErrorState error={error} />)

    expect(screen.getByText('The title is required.')).toBeInTheDocument()
    expect(screen.getByText(/req_abc123/)).toBeInTheDocument()
  })

  it('renders a custom title', () => {
    const error = new ApiError('NOT_FOUND', 'Project not found.', 'req_xyz789', {}, 404)

    render(<ErrorState error={error} title="Couldn't load the project" />)

    expect(screen.getByText("Couldn't load the project")).toBeInTheDocument()
  })

  it('falls back to a generic message for a non-API error', () => {
    render(<ErrorState error={new Error('boom')} />)

    expect(screen.getByText('boom')).toBeInTheDocument()
    expect(screen.queryByText(/Request ID/)).not.toBeInTheDocument()
  })

  it('falls back to "Unknown error." for a non-Error value', () => {
    render(<ErrorState error="not an error object" />)

    expect(screen.getByText('Unknown error.')).toBeInTheDocument()
  })
})
