import { useState } from 'react'
import { toast } from 'sonner'
import {
  downloadHandoffUrl,
  useCreateHandoff,
  useHandoff,
  useHandoffs,
  usePublishHandoff,
  useUnpublishHandoff,
  useValidateHandoff,
  type HandoffTarget,
} from '@/api/hooks'
import { EmptyState } from '@/components/EmptyState'
import { ErrorState } from '@/components/ErrorState'
import { HandoffPreview } from '@/components/handoff/HandoffPreview'
import { HandoffWizard } from '@/components/handoff/HandoffWizard'
import { LoadingState } from '@/components/LoadingState'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { useProjectOutlet } from '@/lib/project-outlet'

function usePublishing(projectId: string, publishedHandoffId: string | null) {
  const publish = usePublishHandoff(projectId)
  const unpublish = useUnpublishHandoff(projectId)
  return {
    isPublished: (handoffId: string) => publishedHandoffId === handoffId,
    publishing: publish.isPending || unpublish.isPending,
    publish: (handoffId: string) => {
      publish.mutate(handoffId, {
        onSuccess: () => { toast.success('Published for MCP.') },
        onError: (error) => { toast.error(error instanceof Error ? error.message : 'Could not publish this handoff.') },
      })
    },
    unpublish: () => {
      unpublish.mutate(undefined, {
        onSuccess: () => { toast.success('Unpublished.') },
        onError: (error) => { toast.error(error instanceof Error ? error.message : 'Could not unpublish.') },
      })
    },
  }
}

function NewHandoff({
  projectId,
  publishedHandoffId,
  onCreated,
}: {
  projectId: string
  publishedHandoffId: string | null
  onCreated: () => void
}) {
  const [target, setTarget] = useState<HandoffTarget>('claude')
  const [budgetTokens, setBudgetTokens] = useState<number | undefined>(undefined)
  const [overrideWarnings, setOverrideWarnings] = useState(false)
  const validate = useValidateHandoff(projectId)
  const create = useCreateHandoff(projectId)
  const publishing = usePublishing(projectId, publishedHandoffId)

  return (
    <HandoffWizard
      target={target}
      onTargetChange={(value) => {
        setTarget(value)
        validate.reset()
      }}
      budgetTokens={budgetTokens}
      onBudgetChange={(value) => {
        setBudgetTokens(value)
        validate.reset()
      }}
      onValidate={() => {
        validate.mutate(
          { target, budgetTokens },
          {
            onError: (error) => {
              toast.error(error instanceof Error ? error.message : 'Could not validate.')
            },
          },
        )
      }}
      validating={validate.isPending}
      validation={validate.data}
      overrideWarnings={overrideWarnings}
      onOverrideWarningsChange={setOverrideWarnings}
      onCreate={() => {
        create.mutate(
          { target, budgetTokens, overrideWarnings },
          {
            onSuccess: () => {
              toast.success('Handoff created.')
              onCreated()
            },
            onError: (error) => {
              toast.error(error instanceof Error ? error.message : 'Could not create the handoff.')
            },
          },
        )
      }}
      creating={create.isPending}
      handoff={create.data}
      onCopy={() => {
        if (create.data) {
          void navigator.clipboard.writeText(create.data.content_markdown)
          toast.success('Copied to clipboard.')
        }
      }}
      downloadJsonUrl={create.data ? downloadHandoffUrl(projectId, create.data.id, 'json') : undefined}
      downloadMarkdownUrl={create.data ? downloadHandoffUrl(projectId, create.data.id, 'markdown') : undefined}
      isPublished={create.data ? publishing.isPublished(create.data.id) : false}
      publishing={publishing.publishing}
      onPublish={create.data ? () => { publishing.publish(create.data.id) } : undefined}
      onUnpublish={create.data ? publishing.unpublish : undefined}
    />
  )
}

function HandoffDetailView({
  projectId,
  handoffId,
  publishedHandoffId,
}: {
  projectId: string
  handoffId: string
  publishedHandoffId: string | null
}) {
  const handoff = useHandoff(projectId, handoffId)
  const publishing = usePublishing(projectId, publishedHandoffId)

  if (handoff.isPending) return <LoadingState rows={3} />
  if (handoff.isError) return <ErrorState error={handoff.error} title="Couldn't load the handoff" />

  return (
    <HandoffPreview
      handoff={handoff.data}
      onCopy={() => {
        void navigator.clipboard.writeText(handoff.data.content_markdown)
        toast.success('Copied to clipboard.')
      }}
      downloadJsonUrl={downloadHandoffUrl(projectId, handoffId, 'json')}
      downloadMarkdownUrl={downloadHandoffUrl(projectId, handoffId, 'markdown')}
      isPublished={publishing.isPublished(handoffId)}
      publishing={publishing.publishing}
      onPublish={() => { publishing.publish(handoffId) }}
      onUnpublish={publishing.unpublish}
    />
  )
}

export default function ProjectHandoffs() {
  const { project } = useProjectOutlet()
  const handoffs = useHandoffs(project.id)
  const [view, setView] = useState<{ kind: 'list' } | { kind: 'new' } | { kind: 'detail'; id: string }>({
    kind: 'list',
  })

  if (view.kind === 'new') {
    return (
      <div className="mx-auto max-w-3xl space-y-4">
        <div className="flex items-center justify-between">
          <h1 className="text-2xl font-semibold tracking-tight">New handoff</h1>
          <Button variant="ghost" onClick={() => { setView({ kind: 'list' }) }}>
            Back
          </Button>
        </div>
        <NewHandoff
          projectId={project.id}
          publishedHandoffId={project.published_handoff_id ?? null}
          onCreated={() => {
            // stay on the wizard so the result stays visible; user can go Back to see it in the list
          }}
        />
      </div>
    )
  }

  if (view.kind === 'detail') {
    return (
      <div className="mx-auto max-w-3xl space-y-4">
        <div className="flex items-center justify-between">
          <h1 className="text-2xl font-semibold tracking-tight">Handoff</h1>
          <Button variant="ghost" onClick={() => { setView({ kind: 'list' }) }}>
            Back
          </Button>
        </div>
        <HandoffDetailView
          projectId={project.id}
          handoffId={view.id}
          publishedHandoffId={project.published_handoff_id ?? null}
        />
      </div>
    )
  }

  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-semibold tracking-tight">Handoffs</h1>
        <Button onClick={() => { setView({ kind: 'new' }) }}>New handoff</Button>
      </div>

      {handoffs.isPending ? <LoadingState rows={3} /> : null}
      {handoffs.isError ? <ErrorState error={handoffs.error} title="Couldn't load handoffs" /> : null}
      {handoffs.data && handoffs.data.length === 0 ? (
        <EmptyState title="No handoffs yet." description="Create one to hand this project off to an AI agent." />
      ) : null}
      {handoffs.data?.map((item) => (
        <Card
          key={item.id}
          className="cursor-pointer"
          onClick={() => { setView({ kind: 'detail', id: item.id }) }}
        >
          <CardContent className="flex items-center justify-between py-3">
            <div className="space-y-0.5">
              <p className="flex items-center gap-2 text-sm font-medium capitalize">
                {item.target}
                {project.published_handoff_id === item.id ? (
                  <Badge className="bg-emerald-600 text-white">published for MCP</Badge>
                ) : null}
              </p>
              <p className="text-xs text-muted-foreground">{new Date(item.created_at).toLocaleString()}</p>
            </div>
            <p className="text-xs text-muted-foreground">{item.output_token_estimate.value} tokens</p>
          </CardContent>
        </Card>
      ))}
    </div>
  )
}
