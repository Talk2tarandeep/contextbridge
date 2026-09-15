import { Outlet, useParams } from 'react-router-dom'
import { useProject, useRealtime } from '@/api/hooks'
import { ErrorState } from '@/components/ErrorState'
import { LoadingState } from '@/components/LoadingState'

/** Resolves `:projectId` once for every nested project page, so each page only has to handle its
 * own data, not "does this project exist / am I allowed to see it." Also the one place that opens
 * this project's WebSocket subscription (PLAN §19 Phase 17): every page under `/app/p/:projectId`
 * shares it, rather than each page managing its own connection. */
export function ProjectShell() {
  const { projectId } = useParams<{ projectId: string }>()
  const project = useProject(projectId)
  useRealtime(projectId)

  if (project.isPending) return <LoadingState rows={5} />
  if (project.isError) return <ErrorState error={project.error} title="Couldn't load this project" />

  return <Outlet context={{ project: project.data }} />
}
