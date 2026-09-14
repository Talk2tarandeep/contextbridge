import { QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { RequireAuth } from '@/components/RequireAuth'
import { ThemeProvider } from '@/components/theme-provider'
import { Toaster } from '@/components/ui/sonner'
import { AppShell } from '@/components/layout/AppShell'
import { ProjectShell } from '@/components/layout/ProjectShell'
import { queryClient } from '@/lib/query-client'
import Landing from '@/pages/Landing'
import Login from '@/pages/Login'
import ProjectContext from '@/pages/ProjectContext'
import ProjectHandoffs from '@/pages/ProjectHandoffs'
import ProjectImport from '@/pages/ProjectImport'
import ProjectOverview from '@/pages/ProjectOverview'
import ProjectVersions from '@/pages/ProjectVersions'
import Projects from '@/pages/Projects'
import Settings from '@/pages/Settings'

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ThemeProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/" element={<Landing />} />
            <Route path="/login" element={<Login />} />
            <Route
              path="/app"
              element={
                <RequireAuth>
                  <AppShell />
                </RequireAuth>
              }
            >
              <Route index element={<Navigate to="projects" replace />} />
              <Route path="projects" element={<Projects />} />
              <Route path="settings" element={<Settings />} />
              <Route path="p/:projectId" element={<ProjectShell />}>
                <Route index element={<Navigate to="overview" replace />} />
                <Route path="overview" element={<ProjectOverview />} />
                <Route path="context" element={<ProjectContext />} />
                <Route path="import" element={<ProjectImport />} />
                <Route path="versions" element={<ProjectVersions />} />
                <Route path="handoffs" element={<ProjectHandoffs />} />
              </Route>
            </Route>
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </BrowserRouter>
        <Toaster />
      </ThemeProvider>
    </QueryClientProvider>
  )
}
