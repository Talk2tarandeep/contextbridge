import { AlertCircle, ArrowRight, CheckCircle2, Clock, GitCommitHorizontal, ShieldAlert, User } from 'lucide-react'
import { Link } from 'react-router-dom'
import { toast } from 'sonner'
import { useGitSync, useProjectContext } from '@/api/hooks'
import { ErrorState } from '@/components/ErrorState'
import { GitPanel } from '@/components/git/GitPanel'
import { LoadingState } from '@/components/LoadingState'
import { QualityDimensions, QualityRing } from '@/components/quality/QualityRing'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { useProjectOutlet } from '@/lib/project-outlet'

export default function ProjectOverview() {
  const { project } = useProjectOutlet()
  const ctx = useProjectContext(project.id)
  const sync = useGitSync(project.id)

  if (ctx.isPending) return <LoadingState rows={4} />
  if (ctx.isError) return <ErrorState error={ctx.error} title="Couldn't load the context" />
  const { meta, content, live } = ctx.data
  const tasks = content.tasks ?? []

  const currentTask = tasks.find((task) => task.id === live.current_task_id)
  const activeTasks = tasks.filter((task) => task.status === 'active')

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">{project.name}</h1>
        <p className="text-sm text-muted-foreground">{content.project?.goal?.text || 'No goal set yet.'}</p>
      </div>

      <div className="grid gap-4 sm:grid-cols-3">
        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center gap-1.5">
              <GitCommitHorizontal className="size-3.5" /> Version
            </CardDescription>
            <CardTitle className="text-2xl">v{meta.version}</CardTitle>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center gap-1.5">
              <User className="size-3.5" /> Last agent
            </CardDescription>
            <CardTitle className="text-2xl capitalize">{live.last_agent ?? '—'}</CardTitle>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center gap-1.5">
              <Clock className="size-3.5" /> Pending imports
            </CardDescription>
            <CardTitle className="text-2xl">{live.pending_proposals}</CardTitle>
          </CardHeader>
        </Card>
      </div>

      {live.pending_proposals > 0 ? (
        <Card className="border-amber-500/40 bg-amber-500/5">
          <CardContent className="flex items-center justify-between py-4">
            <div className="flex items-center gap-2 text-sm">
              <AlertCircle className="size-4 text-amber-600" />
              {live.pending_proposals} import{live.pending_proposals === 1 ? '' : 's'} awaiting review.
            </div>
            <Button asChild size="sm" variant="outline">
              <Link to={`/app/p/${project.id}/import`}>
                Review <ArrowRight />
              </Link>
            </Button>
          </CardContent>
        </Card>
      ) : null}

      {(live.open_conflicts ?? []).length > 0 ? (
        <Card className="border-destructive/40 bg-destructive/5">
          <CardContent className="flex items-center justify-between py-4">
            <div className="flex items-center gap-2 text-sm">
              <ShieldAlert className="size-4 text-destructive" />
              {(live.open_conflicts ?? []).length} unresolved conflict{(live.open_conflicts ?? []).length === 1 ? '' : 's'}.
            </div>
            <Button asChild size="sm" variant="outline">
              <Link to={`/app/p/${project.id}/conflicts`}>
                Resolve <ArrowRight />
              </Link>
            </Button>
          </CardContent>
        </Card>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle>Context quality</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-4 sm:flex-row sm:items-start">
          <QualityRing quality={live.quality} />
          <div className="min-w-0 flex-1">
            <QualityDimensions quality={live.quality} />
          </div>
        </CardContent>
      </Card>

      {project.repo_path ? (
        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <h2 className="text-lg font-semibold tracking-tight">Git</h2>
            <Button asChild size="sm" variant="ghost">
              <Link to={`/app/p/${project.id}/git`}>
                Full view <ArrowRight />
              </Link>
            </Button>
          </div>
          <GitPanel
            state={live.git}
            repoLinked
            syncing={sync.isPending}
            onSync={() => {
              sync.mutate(undefined, {
                onSuccess: () => { toast.success('Synced.') },
                onError: (error) => { toast.error(error instanceof Error ? error.message : 'Could not sync.') },
              })
            }}
          />
        </div>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle>Current task</CardTitle>
        </CardHeader>
        <CardContent>
          {currentTask ? (
            <p className="text-sm">{currentTask.title}</p>
          ) : activeTasks.length > 0 ? (
            <ul className="space-y-1">
              {activeTasks.slice(0, 5).map((task) => (
                <li key={task.id} className="flex items-center gap-2 text-sm">
                  <CheckCircle2 className="size-3.5 text-muted-foreground" /> {task.title}
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted-foreground">No active task yet.</p>
          )}
        </CardContent>
      </Card>

      <div className="flex flex-wrap gap-2">
        <Badge variant="secondary">{(content.decisions ?? []).length} decisions</Badge>
        <Badge variant="secondary">{tasks.length} tasks</Badge>
        <Badge variant="secondary">{(content.failed_attempts ?? []).length} failed attempts</Badge>
        <Badge variant="secondary">{(content.bugs ?? []).length} bugs</Badge>
      </div>
    </div>
  )
}
