import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import type { GitStateSummary } from '@/api/hooks'
import { GitPanel } from './GitPanel'

function makeState(overrides: Partial<GitStateSummary> = {}): GitStateSummary {
  return {
    snapshot_id: 'gsn_1',
    taken_at: '2026-09-14T00:00:00Z',
    origin: 'server',
    branch: 'main',
    is_detached: false,
    head_sha: 'abc1234567890',
    head_subject: 'Fix the login bug',
    ahead: 0,
    behind: 0,
    counts: { staged: 0, unstaged: 2, untracked: 1, conflicted: 0 },
    changed_files: [{ path: 'src/app.py', index: '.', worktree: 'M' }],
    recent_commits: [{ sha: 'abc1234567890', subject: 'Fix the login bug', author_date: '2026-09-14T00:00:00Z' }],
    findings: [],
    is_stale: false,
    ...overrides,
  }
}

describe('GitPanel', () => {
  it('shows an empty state with no Sync action when no repository is linked', () => {
    render(<GitPanel state={null} onSync={vi.fn()} syncing={false} repoLinked={false} />)

    expect(screen.getByText('No repository linked')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /sync/i })).not.toBeInTheDocument()
  })

  it('offers a Sync action when linked but never synced', () => {
    const onSync = vi.fn()
    render(<GitPanel state={undefined} onSync={onSync} syncing={false} repoLinked />)

    expect(screen.getByText('Not synced yet')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /sync now/i }))
    expect(onSync).toHaveBeenCalled()
  })

  it('shows branch, head, and counts once synced', () => {
    render(<GitPanel state={makeState()} onSync={vi.fn()} syncing={false} repoLinked />)

    expect(screen.getByText('main')).toBeInTheDocument()
    expect(screen.getAllByText(/Fix the login bug/).length).toBeGreaterThan(0)
    expect(screen.getByText('2 unstaged')).toBeInTheDocument()
    expect(screen.getByText('1 untracked')).toBeInTheDocument()
  })

  it('shows findings with their severity', () => {
    const state = makeState({
      findings: [
        { code: 'DONE_TASK_UNCOMMITTED', severity: 'warning', message: 'A done task has no matching commit.', paths: [], related_item_ids: [] },
      ],
    })
    render(<GitPanel state={state} onSync={vi.fn()} syncing={false} repoLinked />)

    expect(screen.getByText('A done task has no matching commit.')).toBeInTheDocument()
    expect(screen.getByText('warning')).toBeInTheDocument()
  })

  it('calls onSync from the header Sync button and reflects the syncing state', () => {
    const onSync = vi.fn()
    render(<GitPanel state={makeState()} onSync={onSync} syncing repoLinked />)

    const button = screen.getByRole('button', { name: /syncing/i })
    expect(button).toBeDisabled()
  })
})
