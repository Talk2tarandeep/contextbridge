import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen } from '@testing-library/react'
import type { ReactNode } from 'react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { CommandPalette } from './CommandPalette'
import { ThemeProvider } from './theme-provider'

function LocationProbe() {
  const location = useLocation()
  return <div data-testid="location">{location.pathname}</div>
}

function renderPalette({ projectId }: { projectId?: string } = {}) {
  const queryClient = new QueryClient()
  const initialPath = projectId ? `/app/p/${projectId}/overview` : '/app/projects'
  const shell = (
    <>
      <CommandPalette />
      <LocationProbe />
    </>
  )
  const wrapper = (
    <QueryClientProvider client={queryClient}>
      <ThemeProvider>
        <MemoryRouter initialEntries={[initialPath]}>
          <Routes>
            <Route path="/app/p/:projectId/*" element={shell} />
            <Route path="*" element={shell} />
          </Routes>
        </MemoryRouter>
      </ThemeProvider>
    </QueryClientProvider>
  )
  return render(wrapper as ReactNode)
}

describe('CommandPalette', () => {
  it('is closed until the trigger is clicked', () => {
    renderPalette()

    expect(screen.queryByPlaceholderText('Type a command or search...')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /search or jump to/i }))
    expect(screen.getByPlaceholderText('Type a command or search...')).toBeInTheDocument()
  })

  it('opens on Cmd/Ctrl+K from anywhere on the page', () => {
    renderPalette()

    fireEvent.keyDown(document, { key: 'k', ctrlKey: true })
    expect(screen.getByPlaceholderText('Type a command or search...')).toBeInTheDocument()

    fireEvent.keyDown(document, { key: 'k', ctrlKey: true })
    expect(screen.queryByPlaceholderText('Type a command or search...')).not.toBeInTheDocument()
  })

  it('lists global destinations, and navigates + closes on selection', () => {
    renderPalette()
    fireEvent.click(screen.getByRole('button', { name: /search or jump to/i }))

    expect(screen.getByText('Projects')).toBeInTheDocument()
    expect(screen.getByText('MCP')).toBeInTheDocument()
    expect(screen.getByText('Settings')).toBeInTheDocument()

    fireEvent.click(screen.getByText('MCP'))

    expect(screen.getByTestId('location')).toHaveTextContent('/app/mcp')
    expect(screen.queryByPlaceholderText('Type a command or search...')).not.toBeInTheDocument()
  })

  it('lists the current project section only when inside a project', () => {
    renderPalette({ projectId: 'prj_1' })
    fireEvent.click(screen.getByRole('button', { name: /search or jump to/i }))

    expect(screen.getByText('This project')).toBeInTheDocument()
    expect(screen.getByText('Conflicts')).toBeInTheDocument()

    fireEvent.click(screen.getByText('Conflicts'))
    expect(screen.getByTestId('location')).toHaveTextContent('/app/p/prj_1/conflicts')
  })
})
