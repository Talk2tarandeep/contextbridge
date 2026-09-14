import { AlertTriangle } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import {
  useApplyProposal,
  useImport,
  useImports,
  useJob,
  useProposal,
  useRejectProposal,
  useStartImport,
  type ImportProvider,
} from '@/api/hooks'
import { ErrorState } from '@/components/ErrorState'
import { LoadingState } from '@/components/LoadingState'
import { ProposalReview } from '@/components/proposal/ProposalReview'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Label } from '@/components/ui/label'
import { Progress } from '@/components/ui/progress'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Textarea } from '@/components/ui/textarea'
import { useProjectOutlet } from '@/lib/project-outlet'

const PROVIDERS: readonly ImportProvider[] = ['auto', 'heuristic', 'anthropic', 'openai_compatible']
const ACTIVE_STATUSES = new Set(['queued', 'running'])

function StartImportForm({ onStarted }: { onStarted: (importId: string, jobId: string) => void }) {
  const { project } = useProjectOutlet()
  const [rawText, setRawText] = useState('')
  const [provider, setProvider] = useState<ImportProvider>('auto')
  const [consent, setConsent] = useState(true)
  const start = useStartImport(project.id)

  return (
    <form
      className="space-y-4"
      onSubmit={(event) => {
        event.preventDefault()
        start.mutate(
          { rawText, provider, consent },
          {
            onSuccess: (result) => {
              onStarted(result.import_id, result.job_id)
            },
            onError: (error) => {
              toast.error(error instanceof Error ? error.message : 'Could not start the import.')
            },
          },
        )
      }}
    >
      <div className="space-y-2">
        <Label htmlFor="import-text">Paste a conversation</Label>
        <Textarea
          id="import-text"
          required
          rows={12}
          value={rawText}
          onChange={(event) => {
            setRawText(event.target.value)
          }}
        />
      </div>
      <div className="flex items-end gap-6">
        <div className="space-y-2">
          <Label>Extraction method</Label>
          <Select value={provider} onValueChange={(value) => { setProvider(value as ImportProvider) }}>
            <SelectTrigger className="w-48 capitalize">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {PROVIDERS.map((option) => (
                <SelectItem key={option} value={option} className="capitalize">
                  {option.replaceAll('_', ' ')}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <label className="flex items-center gap-2 pb-2 text-sm">
          <Checkbox
            checked={consent}
            onCheckedChange={(value) => {
              setConsent(value === true)
            }}
          />
          I have permission to import this conversation
        </label>
      </div>
      <Button type="submit" disabled={start.isPending || !consent}>
        {start.isPending ? 'Starting…' : 'Start import'}
      </Button>
    </form>
  )
}

function ImportProgress({
  projectId,
  importId,
  jobId,
  onReset,
}: {
  projectId: string
  importId: string
  jobId: string
  onReset: () => void
}) {
  const job = useJob(jobId)
  const importView = useImport(projectId, importId)

  if (job.isPending) return <LoadingState rows={2} />
  if (job.isError) return <ErrorState error={job.error} title="Couldn't check the import job" />

  if (job.data.status === 'failed') {
    return (
      <div className="space-y-3">
        <Alert variant="destructive" role="alert">
          <AlertTriangle className="size-4" aria-hidden="true" />
          <AlertTitle>Import failed</AlertTitle>
          <AlertDescription>
            <p>{job.data.error_message ?? 'The import failed.'}</p>
            {job.data.error_code ? (
              <p className="mt-1 font-mono text-xs opacity-70">{job.data.error_code}</p>
            ) : null}
          </AlertDescription>
        </Alert>
        <Button variant="outline" onClick={onReset}>
          Try another import
        </Button>
      </div>
    )
  }

  if (ACTIVE_STATUSES.has(job.data.status)) {
    return (
      <div className="space-y-3">
        <p className="text-sm text-muted-foreground">{job.data.stage ?? 'Processing…'}</p>
        <Progress value={job.data.progress * 100} />
      </div>
    )
  }

  if (importView.isPending) return <LoadingState rows={2} />
  if (importView.isError) return <ErrorState error={importView.error} title="Couldn't load the import" />

  if (!importView.data.proposal_id) {
    return (
      <div className="space-y-3">
        <p className="text-sm text-muted-foreground">
          The import finished with no proposed changes ({importView.data.status}).
        </p>
        <Button variant="outline" onClick={onReset}>
          Start another import
        </Button>
      </div>
    )
  }

  return (
    <ProposalReviewLoader
      projectId={projectId}
      proposalId={importView.data.proposal_id}
      injectionFindings={importView.data.injection_findings.length}
      onReset={onReset}
    />
  )
}

function ProposalReviewLoader({
  projectId,
  proposalId,
  injectionFindings,
  onReset,
}: {
  projectId: string
  proposalId: string
  injectionFindings: number
  onReset: () => void
}) {
  const proposal = useProposal(projectId, proposalId)
  const apply = useApplyProposal(projectId, proposalId)
  const reject = useRejectProposal(projectId, proposalId)

  if (proposal.isPending) return <LoadingState rows={3} />
  if (proposal.isError) return <ErrorState error={proposal.error} title="Couldn't load the proposal" />

  return (
    <div className="space-y-4">
      {injectionFindings > 0 ? (
        <Badge variant="destructive">
          {injectionFindings} possible injection {injectionFindings === 1 ? 'pattern' : 'patterns'} detected
        </Badge>
      ) : null}
      <ProposalReview
        proposal={proposal.data}
        applying={apply.isPending}
        rejecting={reject.isPending}
        onApply={(selectedChangeIds, releasedQuarantineIds) => {
          apply.mutate(
            { selectedChangeIds, releasedQuarantineIds },
            {
              onSuccess: () => {
                toast.success('Changes applied.')
                onReset()
              },
              onError: (error) => {
                toast.error(error instanceof Error ? error.message : 'Could not apply the changes.')
              },
            },
          )
        }}
        onReject={(note) => {
          reject.mutate(note, {
            onSuccess: () => {
              toast.success('Proposal rejected.')
              onReset()
            },
            onError: (error) => {
              toast.error(error instanceof Error ? error.message : 'Could not reject the proposal.')
            },
          })
        }}
      />
    </div>
  )
}

function PendingImportBanner({ importId, onReview }: { importId: string; onReview: () => void }) {
  return (
    <Alert>
      <AlertTriangle className="size-4" aria-hidden="true" />
      <AlertTitle>You have a pending import</AlertTitle>
      <AlertDescription className="flex items-center justify-between gap-4">
        <span className="font-mono text-xs">{importId}</span>
        <Button size="sm" variant="outline" onClick={onReview}>
          Review
        </Button>
      </AlertDescription>
    </Alert>
  )
}

export default function ProjectImport() {
  const { project } = useProjectOutlet()
  const [active, setActive] = useState<{ importId: string; jobId: string } | null>(null)
  const [resuming, setResuming] = useState<string | null>(null)
  const imports = useImports(project.id)

  const pending = imports.data?.find((row) => row.status === 'proposed' && row.proposal_id)

  if (active) {
    return (
      <div className="mx-auto max-w-3xl space-y-6">
        <h1 className="text-2xl font-semibold tracking-tight">Import</h1>
        <ImportProgress
          projectId={project.id}
          importId={active.importId}
          jobId={active.jobId}
          onReset={() => {
            setActive(null)
          }}
        />
      </div>
    )
  }

  if (resuming) {
    const resumingImport = imports.data?.find((row) => row.id === resuming)
    return (
      <div className="mx-auto max-w-3xl space-y-6">
        <h1 className="text-2xl font-semibold tracking-tight">Import</h1>
        {resumingImport?.proposal_id ? (
          <ProposalReviewLoader
            projectId={project.id}
            proposalId={resumingImport.proposal_id}
            injectionFindings={resumingImport.injection_findings.length}
            onReset={() => {
              setResuming(null)
            }}
          />
        ) : (
          <LoadingState rows={3} />
        )}
      </div>
    )
  }

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Import</h1>
        <p className="text-sm text-muted-foreground">
          Paste an AI coding session. ContextBridge extracts tasks, decisions, and other context and
          proposes changes for you to review.
        </p>
      </div>

      {pending ? (
        <PendingImportBanner
          importId={pending.id}
          onReview={() => {
            setResuming(pending.id)
          }}
        />
      ) : null}

      <StartImportForm
        onStarted={(importId, jobId) => {
          setActive({ importId, jobId })
        }}
      />
    </div>
  )
}
