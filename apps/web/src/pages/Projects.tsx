import { FolderKanban, Plus } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useCreateProject, useHandoffs, useProjects, useQuality } from '@/api/hooks'
import { EmptyState } from '@/components/EmptyState'
import { ErrorState } from '@/components/ErrorState'
import { LoadingState } from '@/components/LoadingState'
import { QualityRing } from '@/components/quality/QualityRing'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'

function slugify(name: string): string {
  return name
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 63)
}

function NewProjectDialog() {
  const [open, setOpen] = useState(false)
  const [name, setName] = useState('')
  const [slug, setSlug] = useState('')
  const [slugTouched, setSlugTouched] = useState(false)
  const [goal, setGoal] = useState('')
  const create = useCreateProject()

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        setOpen(next)
        if (!next) create.reset()
      }}
    >
      <DialogTrigger asChild>
        <Button>
          <Plus /> New project
        </Button>
      </DialogTrigger>
      <DialogContent>
        <form
          onSubmit={(event) => {
            event.preventDefault()
            create.mutate(
              { name, slug, goal, description: '' },
              { onSuccess: () => { setOpen(false); setName(''); setSlug(''); setSlugTouched(false); setGoal('') } },
            )
          }}
        >
          <DialogHeader>
            <DialogTitle>New project</DialogTitle>
            <DialogDescription>Creates version 1 with an optional goal.</DialogDescription>
          </DialogHeader>
          <div className="space-y-4 py-4">
            <div className="space-y-2">
              <Label htmlFor="new-project-name">Name</Label>
              <Input
                id="new-project-name"
                required
                value={name}
                onChange={(event) => {
                  setName(event.target.value)
                  if (!slugTouched) setSlug(slugify(event.target.value))
                }}
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="new-project-slug">Slug</Label>
              <Input
                id="new-project-slug"
                required
                pattern="^[a-z0-9][a-z0-9-]{1,62}$"
                value={slug}
                onChange={(event) => {
                  setSlug(event.target.value)
                  setSlugTouched(true)
                }}
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="new-project-goal">Goal (optional)</Label>
              <Textarea
                id="new-project-goal"
                value={goal}
                onChange={(event) => {
                  setGoal(event.target.value)
                }}
              />
            </div>
            {create.isError ? <ErrorState error={create.error} title="Couldn't create the project" /> : null}
          </div>
          <DialogFooter>
            <Button type="submit" disabled={create.isPending}>
              {create.isPending ? 'Creating…' : 'Create project'}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

/** Health and savings: this project's live quality score, and how much smaller its most recent
 * handoff was than the full context it was packed from (PLAN §17's dashboard "health and savings
 * cards"). Its own component so each card's two extra reads run independently and don't block the
 * project list itself from rendering. */
function ProjectHealthBadges({ projectId }: { projectId: string }) {
  const quality = useQuality(projectId)
  const handoffs = useHandoffs(projectId)
  const latestHandoff = handoffs.data?.at(-1)
  const savingsPercent = latestHandoff
    ? Math.round(
        (1 - latestHandoff.output_token_estimate.value / latestHandoff.full_context_token_estimate.value) * 100,
      )
    : undefined

  return (
    <div className="flex items-center gap-3">
      {quality.data ? <QualityRing quality={quality.data} size={40} /> : null}
      {savingsPercent !== undefined && savingsPercent > 0 ? (
        <Badge variant="secondary">{savingsPercent}% smaller handoff</Badge>
      ) : null}
    </div>
  )
}

export default function Projects() {
  const projects = useProjects()

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Projects</h1>
          <p className="text-sm text-muted-foreground">Every project's versioned knowledge, in one place.</p>
        </div>
        <NewProjectDialog />
      </div>

      {projects.isPending ? <LoadingState rows={3} /> : null}
      {projects.isError ? <ErrorState error={projects.error} title="Couldn't load your projects" /> : null}
      {projects.data && projects.data.length === 0 ? (
        <EmptyState
          icon={FolderKanban}
          title="No projects yet"
          description="Create your first project to start capturing decisions, tasks, and failed approaches."
          action={<NewProjectDialog />}
        />
      ) : null}
      {projects.data && projects.data.length > 0 ? (
        <div className="grid gap-3 sm:grid-cols-2">
          {projects.data.map((project) => (
            <Link key={project.id} to={`/app/p/${project.id}/overview`}>
              <Card className="h-full transition-colors hover:border-primary/50">
                <CardHeader className="flex-row items-center justify-between space-y-0">
                  <div>
                    <CardTitle>{project.name}</CardTitle>
                    <CardDescription>v{project.head_number} · {project.status}</CardDescription>
                  </div>
                </CardHeader>
                <CardContent>
                  <ProjectHealthBadges projectId={project.id} />
                </CardContent>
              </Card>
            </Link>
          ))}
        </div>
      ) : null}
    </div>
  )
}
