import {
  Activity,
  ArrowLeftRight,
  FileDown,
  FolderKanban,
  GitBranch,
  History,
  LayoutDashboard,
  Radio,
  ShieldAlert,
  UploadCloud,
} from 'lucide-react'
import type { ComponentType } from 'react'

export interface NavItem {
  to: string
  label: string
  icon: ComponentType<{ className?: string }>
}

export const globalNav: NavItem[] = [
  { to: '/app/projects', label: 'Projects', icon: FolderKanban },
  { to: '/app/mcp', label: 'MCP', icon: Radio },
]

export function projectNav(projectId: string): NavItem[] {
  const base = `/app/p/${projectId}`
  return [
    { to: `${base}/overview`, label: 'Overview', icon: LayoutDashboard },
    { to: `${base}/context`, label: 'Context', icon: ArrowLeftRight },
    { to: `${base}/import`, label: 'Import', icon: UploadCloud },
    { to: `${base}/versions`, label: 'Versions', icon: History },
    { to: `${base}/handoffs`, label: 'Handoffs', icon: FileDown },
    { to: `${base}/conflicts`, label: 'Conflicts', icon: ShieldAlert },
    { to: `${base}/git`, label: 'Git', icon: GitBranch },
    { to: `${base}/activity`, label: 'Activity', icon: Activity },
  ]
}
