import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import type { ConflictView } from '@/api/hooks'
import { ConflictCard } from './ConflictCard'

function makeConflict(overrides: Partial<ConflictView> = {}): ConflictView {
  return {
    id: 'cfl_1',
    kind: 'decision_value',
    entity_type: 'decisions',
    entity_id: 'dec_1',
    entity_key: 'database.primary',
    existing_value: { decision: 'Use PostgreSQL' },
    incoming_value: { decision: 'Use MongoDB' },
    incoming_evidence: 'we switched to Mongo for the flexible schema',
    status: 'unresolved',
    resolution_note: null,
    detected_at_version: 4,
    resolved_in_version: null,
    created_at: '2026-09-14T00:00:00Z',
    resolved_at: null,
    ...overrides,
  }
}

describe('ConflictCard', () => {
  it('shows the existing and incoming values side by side, with evidence', () => {
    render(<ConflictCard conflict={makeConflict()} onResolve={vi.fn()} resolving={false} />)

    expect(screen.getByText('database.primary')).toBeInTheDocument()
    expect(screen.getByText(/Use PostgreSQL/)).toBeInTheDocument()
    expect(screen.getByText(/Use MongoDB/)).toBeInTheDocument()
    expect(screen.getByText(/we switched to Mongo/)).toBeInTheDocument()
  })

  it('resolves by keeping the existing value', () => {
    const onResolve = vi.fn()
    render(<ConflictCard conflict={makeConflict()} onResolve={onResolve} resolving={false} />)

    fireEvent.click(screen.getByRole('button', { name: /keep existing/i }))

    expect(onResolve).toHaveBeenCalledWith('keep_existing')
  })

  it('resolves by accepting the incoming value', () => {
    const onResolve = vi.fn()
    render(<ConflictCard conflict={makeConflict()} onResolve={onResolve} resolving={false} />)

    fireEvent.click(screen.getByRole('button', { name: /accept incoming/i }))

    expect(onResolve).toHaveBeenCalledWith('accept_incoming')
  })

  it('resolves with a custom value parsed from the editor', () => {
    const onResolve = vi.fn()
    render(<ConflictCard conflict={makeConflict()} onResolve={onResolve} resolving={false} />)

    fireEvent.click(screen.getByRole('button', { name: /edit and resolve/i }))
    const textarea = screen.getByRole('textbox')
    fireEvent.change(textarea, { target: { value: '{"decision": "Use CockroachDB"}' } })
    fireEvent.click(screen.getByRole('button', { name: /save custom value/i }))

    expect(onResolve).toHaveBeenCalledWith('custom', { decision: 'Use CockroachDB' })
  })

  it('rejects invalid JSON in the custom editor without calling onResolve', () => {
    const onResolve = vi.fn()
    render(<ConflictCard conflict={makeConflict()} onResolve={onResolve} resolving={false} />)

    fireEvent.click(screen.getByRole('button', { name: /edit and resolve/i }))
    fireEvent.change(screen.getByRole('textbox'), { target: { value: '{not json' } })
    fireEvent.click(screen.getByRole('button', { name: /save custom value/i }))

    expect(onResolve).not.toHaveBeenCalled()
    expect(screen.getByText(/not valid json/i)).toBeInTheDocument()
  })

  it('shows the resolution note and version instead of actions once resolved', () => {
    render(
      <ConflictCard
        conflict={makeConflict({ status: 'accepted_incoming', resolution_note: 'Confirmed with the team', resolved_in_version: 7 })}
        onResolve={vi.fn()}
        resolving={false}
      />,
    )

    expect(screen.getByText(/Confirmed with the team/)).toBeInTheDocument()
    expect(screen.getByText(/Resolved in v7/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /keep existing/i })).not.toBeInTheDocument()
  })
})
