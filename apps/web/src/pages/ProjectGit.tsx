import { toast } from 'sonner'
import { useGitState, useGitSync } from '@/api/hooks'
import { ErrorState } from '@/components/ErrorState'
import { GitPanel } from '@/components/git/GitPanel'
import { LoadingState } from '@/components/LoadingState'
import { useProjectOutlet } from '@/lib/project-outlet'

export default function ProjectGit() {
  const { project } = useProjectOutlet()
  const state = useGitState(project.id)
  const sync = useGitSync(project.id)

  if (state.isPending) return <LoadingState rows={4} />
  if (state.isError) return <ErrorState error={state.error} title="Couldn't load Git state" />

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Git</h1>
        <p className="text-sm text-muted-foreground">
          What's actually in the repository, checked against the recorded context (PLAN §11).
        </p>
      </div>

      <GitPanel
        state={state.data}
        repoLinked={project.repo_path !== null && project.repo_path !== undefined}
        syncing={sync.isPending}
        onSync={() => {
          sync.mutate(undefined, {
            onSuccess: () => {
              toast.success('Synced.')
            },
            onError: (error) => {
              toast.error(error instanceof Error ? error.message : 'Could not sync.')
            },
          })
        }}
      />
    </div>
  )
}
