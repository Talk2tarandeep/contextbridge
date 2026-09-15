import {
  Activity,
  ArrowLeftRight,
  FileDown,
  FolderKanban,
  GitBranch,
  History,
  LayoutDashboard,
  LogOut,
  Radio,
  Settings,
  ShieldAlert,
  UploadCloud,
} from 'lucide-react'
import type { ComponentType } from 'react'
import { NavLink, Outlet, useNavigate, useParams } from 'react-router-dom'
import { useLogout, useMe, useProject } from '@/api/hooks'
import { ThemeToggle } from '@/components/ThemeToggle'
import { Avatar, AvatarFallback } from '@/components/ui/avatar'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

const globalNav = [
  { to: '/app/projects', label: 'Projects', icon: FolderKanban },
  { to: '/app/mcp', label: 'MCP', icon: Radio },
]

function projectNav(projectId: string) {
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

function NavItem({ to, label, icon: Icon }: { to: string; label: string; icon: ComponentType<{ className?: string }> }) {
  return (
    <NavLink
      to={to}
      className={({ isActive }) =>
        cn(
          'flex items-center gap-2 rounded-md px-3 py-2 text-sm font-medium transition-colors',
          isActive ? 'bg-accent text-accent-foreground' : 'text-muted-foreground hover:bg-accent/50 hover:text-foreground',
        )
      }
    >
      <Icon className="size-4" />
      {label}
    </NavLink>
  )
}

export function AppShell() {
  const { projectId } = useParams<{ projectId?: string }>()
  const project = useProject(projectId)
  const me = useMe()
  const logout = useLogout()
  const navigate = useNavigate()

  return (
    <div className="grid min-h-svh grid-cols-[240px_1fr]">
      <aside className="flex flex-col gap-6 border-r px-3 py-4">
        <div className="px-2">
          <span className="text-lg font-semibold tracking-tight">ContextBridge</span>
        </div>
        <nav className="flex flex-col gap-1" aria-label="Primary">
          {globalNav.map((item) => (
            <NavItem key={item.to} {...item} />
          ))}
        </nav>
        {projectId ? (
          <div className="flex flex-col gap-1">
            <p className="truncate px-3 text-xs font-medium tracking-wide text-muted-foreground uppercase">
              {project.data?.name ?? 'Project'}
            </p>
            <nav className="flex flex-col gap-1" aria-label="Project">
              {projectNav(projectId).map((item) => (
                <NavItem key={item.to} {...item} />
              ))}
            </nav>
          </div>
        ) : null}
        <div className="mt-auto flex flex-col gap-1">
          <NavItem to="/app/settings" label="Settings" icon={Settings} />
        </div>
      </aside>
      <div className="flex flex-col">
        <header className="flex items-center justify-between border-b px-6 py-3">
          <div />
          <div className="flex items-center gap-2">
            <ThemeToggle />
            <Avatar className="size-8">
              <AvatarFallback>{(me.data?.display_name ?? '?').slice(0, 1).toUpperCase()}</AvatarFallback>
            </Avatar>
            <Button
              variant="ghost"
              size="icon"
              aria-label="Sign out"
              onClick={() => {
                logout.mutate(undefined, { onSuccess: () => navigate('/login', { replace: true }) })
              }}
            >
              <LogOut className="size-4" />
            </Button>
          </div>
        </header>
        <main className="flex-1 overflow-y-auto p-6">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
