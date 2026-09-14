import { useProjectContext } from '@/api/hooks'
import { BugsSection } from '@/components/context/BugsSection'
import { DecisionsSection } from '@/components/context/DecisionsSection'
import { FailedAttemptsSection } from '@/components/context/FailedAttemptsSection'
import { ImportantFilesSection } from '@/components/context/ImportantFilesSection'
import { NotesSection } from '@/components/context/NotesSection'
import { TasksSection } from '@/components/context/TasksSection'
import { TechStackSection } from '@/components/context/TechStackSection'
import { ErrorState } from '@/components/ErrorState'
import { LoadingState } from '@/components/LoadingState'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useProjectOutlet } from '@/lib/project-outlet'

export default function ProjectContext() {
  const { project } = useProjectOutlet()
  const ctx = useProjectContext(project.id)

  if (ctx.isPending) return <LoadingState rows={6} />
  if (ctx.isError) return <ErrorState error={ctx.error} title="Couldn't load the context" />

  const { meta, content } = ctx.data
  const version = meta.version

  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Context</h1>
        <p className="text-sm text-muted-foreground">Version {version}</p>
      </div>

      <Tabs defaultValue="tasks">
        <TabsList className="flex-wrap">
          <TabsTrigger value="tasks">Tasks</TabsTrigger>
          <TabsTrigger value="decisions">Decisions</TabsTrigger>
          <TabsTrigger value="failed_attempts">Failed Attempts</TabsTrigger>
          <TabsTrigger value="bugs">Bugs</TabsTrigger>
          <TabsTrigger value="tech_stack">Tech Stack</TabsTrigger>
          <TabsTrigger value="important_files">Files</TabsTrigger>
          <TabsTrigger value="requirements">Requirements</TabsTrigger>
          <TabsTrigger value="constraints">Constraints</TabsTrigger>
          <TabsTrigger value="current_state">Current State</TabsTrigger>
          <TabsTrigger value="next_actions">Next Actions</TabsTrigger>
          <TabsTrigger value="preferences">Preferences</TabsTrigger>
        </TabsList>

        <TabsContent value="tasks">
          <TasksSection projectId={project.id} version={version} tasks={content.tasks ?? []} />
        </TabsContent>
        <TabsContent value="decisions">
          <DecisionsSection projectId={project.id} version={version} decisions={content.decisions ?? []} />
        </TabsContent>
        <TabsContent value="failed_attempts">
          <FailedAttemptsSection
            projectId={project.id}
            version={version}
            attempts={content.failed_attempts ?? []}
          />
        </TabsContent>
        <TabsContent value="bugs">
          <BugsSection projectId={project.id} version={version} bugs={content.bugs ?? []} />
        </TabsContent>
        <TabsContent value="tech_stack">
          <TechStackSection projectId={project.id} version={version} items={content.tech_stack ?? []} />
        </TabsContent>
        <TabsContent value="important_files">
          <ImportantFilesSection projectId={project.id} version={version} files={content.important_files ?? []} />
        </TabsContent>
        <TabsContent value="requirements">
          <NotesSection
            projectId={project.id}
            version={version}
            title="Requirements"
            section="requirements"
            items={content.requirements ?? []}
            statuses={['active', 'met', 'dropped']}
            categories={['functional', 'non_functional']}
            emptyLabel="No requirements recorded yet."
          />
        </TabsContent>
        <TabsContent value="constraints">
          <NotesSection
            projectId={project.id}
            version={version}
            title="Constraints"
            section="constraints"
            items={content.constraints ?? []}
            statuses={['active', 'dropped']}
            categories={['security', 'performance', 'compliance', 'technical', 'business', 'other']}
            emptyLabel="No constraints recorded yet."
          />
        </TabsContent>
        <TabsContent value="current_state">
          <NotesSection
            projectId={project.id}
            version={version}
            title="Current State"
            section="current_state"
            items={content.current_state ?? []}
            statuses={['active', 'dropped']}
            emptyLabel="No current-state notes yet."
          />
        </TabsContent>
        <TabsContent value="next_actions">
          <NotesSection
            projectId={project.id}
            version={version}
            title="Next Actions"
            section="next_actions"
            items={content.next_actions ?? []}
            statuses={['active', 'dropped']}
            emptyLabel="No next actions recorded yet."
          />
        </TabsContent>
        <TabsContent value="preferences">
          <NotesSection
            projectId={project.id}
            version={version}
            title="Preferences"
            section="preferences"
            items={content.preferences ?? []}
            statuses={['active', 'dropped']}
            emptyLabel="No preferences recorded yet."
          />
        </TabsContent>
      </Tabs>
    </div>
  )
}
