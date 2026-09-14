import { toast } from 'sonner'
import { isVersionConflict } from '@/api/client'
import { useCommitOps, type ContextOp } from '@/api/hooks'

/** Every context edit goes through this: commit, and either a quiet success toast or a clear
 * error one (a stale `base_version` gets its own message, since "reload and try again" is
 * actionable in a way a raw 409 is not). */
export function useContextCommit(projectId: string, version: number) {
  const commit = useCommitOps(projectId)

  function run(ops: ContextOp[], onDone?: () => void) {
    commit.mutate(
      { baseVersion: version, ops },
      {
        onSuccess: () => {
          onDone?.()
        },
        onError: (error) => {
          if (isVersionConflict(error)) {
            toast.error('This project changed elsewhere. Reloading the latest version…')
          } else {
            toast.error(error instanceof Error ? error.message : 'Something went wrong.')
          }
        },
      },
    )
  }

  return { run, isPending: commit.isPending }
}
