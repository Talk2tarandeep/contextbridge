import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { ContextDiff } from '@/api/hooks'
import { DiffViewer } from './DiffViewer'

describe('DiffViewer', () => {
  it('shows an empty state when nothing changed', () => {
    const diff: ContextDiff = { from_version: 1, to_version: 2, sections: {}, documents: {} }

    render(<DiffViewer diff={diff} />)

    expect(screen.getByText('No changes between these versions.')).toBeInTheDocument()
  })

  it('renders added, removed and modified items per section', () => {
    const diff: ContextDiff = {
      from_version: 1,
      to_version: 2,
      documents: {},
      sections: {
        tasks: {
          added: ['tsk_new'],
          removed: ['tsk_gone'],
          modified: [
            {
              id: 'tsk_changed',
              status_change: ['pending', 'active'],
              changed_fields: [{ field: 'title', before: 'Old title', after: 'New title' }],
            },
          ],
        },
      },
    }

    render(<DiffViewer diff={diff} />)

    expect(screen.getByText('tasks')).toBeInTheDocument()
    expect(screen.getByText('tsk_new')).toBeInTheDocument()
    expect(screen.getByText('tsk_gone')).toBeInTheDocument()
    expect(screen.getByText('tsk_changed')).toBeInTheDocument()
    expect(screen.getByText(/pending → active/)).toBeInTheDocument()
    expect(screen.getByText(/Old title/)).toBeInTheDocument()
    expect(screen.getByText(/New title/)).toBeInTheDocument()
  })

  it('renders document changes', () => {
    const diff: ContextDiff = {
      from_version: 1,
      to_version: 2,
      sections: {},
      documents: {
        goal: { status: 'modified', before: 'Old goal', after: 'New goal' },
      },
    }

    render(<DiffViewer diff={diff} />)

    expect(screen.getByText('goal')).toBeInTheDocument()
    expect(screen.getByText('modified')).toBeInTheDocument()
    expect(screen.getByText(/Old goal/)).toBeInTheDocument()
    expect(screen.getByText(/New goal/)).toBeInTheDocument()
  })

  it('skips sections with no actual changes', () => {
    const diff: ContextDiff = {
      from_version: 1,
      to_version: 2,
      documents: {},
      sections: { tasks: { added: [], removed: [], modified: [] } },
    }

    render(<DiffViewer diff={diff} />)

    expect(screen.getByText('No changes between these versions.')).toBeInTheDocument()
    expect(screen.queryByText('tasks')).not.toBeInTheDocument()
  })
})
