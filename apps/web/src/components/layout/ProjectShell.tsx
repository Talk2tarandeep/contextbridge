import { Outlet, useParams } from 'react-router-dom'
import { useProject } from '@/api/hooks'
import { ErrorState } from '@/components/ErrorState'
import { LoadingState } from '@/components/LoadingState'

/** Resolves `:projectId` once for every nested project page, so each page only has to handle its
 * own data, not "does this project exist / am I allowed to see it." */
export function ProjectShell() {
  const { projectId } = useParams<{ projectId: string }>()
  const project = useProject(projectId)

  if (project.isPending) return <LoadingState rows={5} />
  if (project.isError) return <ErrorState error={project.error} title="Couldn't load this project" />

  return <Outlet context={{ project: project.data }} />
}
