import { GitBranch, RefreshCw } from 'lucide-react'
import type { GitStateSummary } from '@/api/hooks'
import { EmptyState } from '@/components/EmptyState'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { cn } from '@/lib/utils'

const SEVERITY_VARIANT: Record<string, 'destructive' | 'secondary' | 'outline'> = {
  error: 'destructive',
  warning: 'secondary',
  info: 'outline',
}

/** Branch, commits, file states, and findings for one Git-linked project (PLAN §11, §17's "Git
 * tab"). Pure presentation: `onSync` is the only callback, so the page decides what "syncing"
 * means (the mutation, its rate limit, its errors). */
export function GitPanel({
  state,
  onSync,
  syncing,
  repoLinked,
}: {
  state: GitStateSummary | null | undefined
  onSync: () => void
  syncing: boolean
  repoLinked: boolean
}) {
  if (!repoLinked) {
    return (
      <EmptyState
        icon={GitBranch}
        title="No repository linked"
        description="Set a repo_path when creating the project to enable Git verification."
      />
    )
  }

  if (!state) {
    return (
      <EmptyState
        icon={GitBranch}
        title="Not synced yet"
        description="Sync to read the repository's current branch, commits, and file states."
        action={
          <Button onClick={onSync} disabled={syncing}>
            <RefreshCw className={cn('size-4', syncing && 'animate-spin')} />
            {syncing ? 'Syncing…' : 'Sync now'}
          </Button>
        }
      />
    )
  }

  const counts = state.counts ?? { staged: 0, unstaged: 0, untracked: 0, conflicted: 0 }
  const findings = state.findings ?? []
  const changedFiles = state.changed_files ?? []
  const recentCommits = state.recent_commits ?? []

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader className="flex-row items-center justify-between space-y-0">
          <div>
            <CardTitle className="flex items-center gap-2">
              <GitBranch className="size-4" />
              {state.branch ?? '(detached HEAD)'}
            </CardTitle>
            {state.head_sha ? (
              <p className="mt-1 font-mono text-xs text-muted-foreground">
                {state.head_sha.slice(0, 10)}
                {state.head_subject ? ` — ${state.head_subject}` : ''}
              </p>
            ) : null}
          </div>
          <Button size="sm" variant="outline" onClick={onSync} disabled={syncing}>
            <RefreshCw className={cn('size-3.5', syncing && 'animate-spin')} />
            {syncing ? 'Syncing…' : 'Sync'}
          </Button>
        </CardHeader>
        <CardContent className="flex flex-wrap gap-2 text-sm">
          {state.ahead ? <Badge variant="secondary">{state.ahead} ahead</Badge> : null}
          {state.behind ? <Badge variant="secondary">{state.behind} behind</Badge> : null}
          <Badge variant="outline">{counts.staged} staged</Badge>
          <Badge variant="outline">{counts.unstaged} unstaged</Badge>
          <Badge variant="outline">{counts.untracked} untracked</Badge>
          {counts.conflicted > 0 ? <Badge variant="destructive">{counts.conflicted} conflicted</Badge> : null}
          {state.is_stale ? <Badge variant="secondary">stale — sync again</Badge> : null}
        </CardContent>
      </Card>

      {findings.length > 0 ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Findings</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2">
            {findings.map((finding) => (
              <div key={`${finding.code}:${finding.message}`} className="flex items-start gap-2 rounded-md border p-2 text-sm">
                <Badge variant={SEVERITY_VARIANT[finding.severity] ?? 'outline'}>{finding.severity}</Badge>
                <div className="min-w-0">
                  <p>{finding.message}</p>
                  {finding.paths && finding.paths.length > 0 ? (
                    <p className="mt-0.5 truncate font-mono text-xs text-muted-foreground">
                      {finding.paths.join(', ')}
                    </p>
                  ) : null}
                </div>
              </div>
            ))}
          </CardContent>
        </Card>
      ) : null}

      {changedFiles.length > 0 ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Changed files</CardTitle>
          </CardHeader>
          <CardContent>
            <ul className="space-y-1 font-mono text-xs">
              {changedFiles.map((file) => (
                <li key={file.path} className="flex items-center gap-2">
                  <span className="text-muted-foreground">
                    {file.index}
                    {file.worktree}
                  </span>
                  {file.path}
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      ) : null}

      {recentCommits.length > 0 ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Recent commits</CardTitle>
          </CardHeader>
          <CardContent>
            <ul className="space-y-1 text-sm">
              {recentCommits.map((commit) => (
                <li key={commit.sha} className="flex items-center gap-2">
                  <span className="font-mono text-xs text-muted-foreground">{commit.sha.slice(0, 7)}</span>
                  {commit.subject}
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      ) : null}
    </div>
  )
}
