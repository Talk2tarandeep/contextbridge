import { useOutletContext } from 'react-router-dom'
import type { ProjectSummary } from '@/api/hooks'

export function useProjectOutlet(): { project: ProjectSummary } {
  return useOutletContext<{ project: ProjectSummary }>()
}
