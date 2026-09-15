import { LogOut, Monitor, Moon, Search, Settings, Sun } from 'lucide-react'
import { useTheme } from 'next-themes'
import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { useLogout } from '@/api/hooks'
import {
  Command,
  CommandDialog,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
  CommandSeparator,
} from '@/components/ui/command'
import { globalNav, projectNav } from '@/lib/nav'

/** ⌘K / Ctrl+K opens a searchable list of every destination and a few quick actions - the same
 * shortcut convention as most dashboards (Linear, GitHub, Vercel). Mounted once in `AppShell`, so
 * it works from anywhere inside the app, not just the current page. */
export function CommandPalette() {
  const [open, setOpen] = useState(false)
  const navigate = useNavigate()
  const { projectId } = useParams<{ projectId?: string }>()
  const { setTheme } = useTheme()
  const logout = useLogout()

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (event.key.toLowerCase() === 'k' && (event.metaKey || event.ctrlKey)) {
        event.preventDefault()
        setOpen((value) => !value)
      }
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  }, [])

  function go(to: string) {
    setOpen(false)
    navigate(to)
  }

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="flex items-center gap-2 rounded-md border bg-background px-3 py-1.5 text-sm text-muted-foreground shadow-xs transition-colors hover:bg-accent/50"
      >
        <Search className="size-4" aria-hidden="true" />
        <span>Search or jump to...</span>
        <kbd className="ml-4 rounded border bg-muted px-1.5 py-0.5 font-mono text-xs">⌘K</kbd>
      </button>
      <CommandDialog open={open} onOpenChange={setOpen}>
        <Command>
          <CommandInput placeholder="Type a command or search..." />
          <CommandList>
            <CommandEmpty>No results found.</CommandEmpty>
            <CommandGroup heading="Go to">
              {globalNav.map((item) => (
                <CommandItem key={item.to} onSelect={() => go(item.to)}>
                  <item.icon className="size-4" />
                  {item.label}
                </CommandItem>
              ))}
              <CommandItem onSelect={() => go('/app/settings')}>
                <Settings className="size-4" />
                Settings
              </CommandItem>
            </CommandGroup>
            {projectId ? (
              <CommandGroup heading="This project">
                {projectNav(projectId).map((item) => (
                  <CommandItem key={item.to} onSelect={() => go(item.to)}>
                    <item.icon className="size-4" />
                    {item.label}
                  </CommandItem>
                ))}
              </CommandGroup>
            ) : null}
            <CommandSeparator />
            <CommandGroup heading="Theme">
              <CommandItem onSelect={() => setTheme('light')}>
                <Sun className="size-4" />
                Light
              </CommandItem>
              <CommandItem onSelect={() => setTheme('dark')}>
                <Moon className="size-4" />
                Dark
              </CommandItem>
              <CommandItem onSelect={() => setTheme('system')}>
                <Monitor className="size-4" />
                System
              </CommandItem>
            </CommandGroup>
            <CommandSeparator />
            <CommandGroup heading="Account">
              <CommandItem
                onSelect={() => {
                  setOpen(false)
                  logout.mutate(undefined, { onSuccess: () => navigate('/login', { replace: true }) })
                }}
              >
                <LogOut className="size-4" />
                Sign out
              </CommandItem>
            </CommandGroup>
          </CommandList>
        </Command>
      </CommandDialog>
    </>
  )
}
