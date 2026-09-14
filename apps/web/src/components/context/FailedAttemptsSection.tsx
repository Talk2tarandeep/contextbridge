import { useState } from 'react'
import type { FailedAttempt } from '@/api/hooks'
import { ItemRow } from '@/components/context/ItemRow'
import { SectionCard } from '@/components/context/SectionCard'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Textarea } from '@/components/ui/textarea'
import { useContextCommit } from '@/lib/use-context-commit'

const OUTCOMES = ['rejected', 'failed', 'abandoned'] as const

function AddFailedAttemptForm({
  projectId,
  version,
  onDone,
}: {
  projectId: string
  version: number
  onDone: () => void
}) {
  const [attempt, setAttempt] = useState('')
  const [outcome, setOutcome] = useState<(typeof OUTCOMES)[number]>('failed')
  const [recommendation, setRecommendation] = useState('')
  const { run, isPending } = useContextCommit(projectId, version)

  return (
    <form
      className="space-y-3"
      onSubmit={(event) => {
        event.preventDefault()
        run(
          [
            {
              op: 'add_item',
              section: 'failed_attempts',
              fields: { attempt, outcome, recommendation: recommendation || undefined },
            },
          ],
          () => {
            setAttempt('')
            setOutcome('failed')
            setRecommendation('')
            onDone()
          },
        )
      }}
    >
      <div className="space-y-2">
        <Label htmlFor="attempt-text">What was tried</Label>
        <Textarea
          id="attempt-text"
          required
          value={attempt}
          onChange={(event) => {
            setAttempt(event.target.value)
          }}
        />
      </div>
      <div className="space-y-2">
        <Label>Outcome</Label>
        <Select value={outcome} onValueChange={(value) => { setOutcome(value as (typeof OUTCOMES)[number]) }}>
          <SelectTrigger className="w-40 capitalize">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {OUTCOMES.map((option) => (
              <SelectItem key={option} value={option} className="capitalize">
                {option}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
      <div className="space-y-2">
        <Label htmlFor="attempt-recommendation">Recommendation (optional)</Label>
        <Textarea
          id="attempt-recommendation"
          value={recommendation}
          onChange={(event) => {
            setRecommendation(event.target.value)
          }}
        />
      </div>
      <Button type="submit" size="sm" disabled={isPending}>
        {isPending ? 'Adding…' : 'Add failed attempt'}
      </Button>
    </form>
  )
}

export function FailedAttemptsSection({
  projectId,
  version,
  attempts,
}: {
  projectId: string
  version: number
  attempts: FailedAttempt[]
}) {
  const { run, isPending } = useContextCommit(projectId, version)

  return (
    <SectionCard
      title="Failed Attempts"
      count={attempts.length}
      emptyLabel="No failed attempts recorded yet."
      addForm={(close) => <AddFailedAttemptForm projectId={projectId} version={version} onDone={close} />}
    >
      {attempts.map((item) => (
        <ItemRow
          key={item.id}
          title={item.attempt}
          subtitle={`${item.outcome}${item.recommendation ? ` — ${item.recommendation}` : ''}`}
          onArchive={() => {
            run([{ op: 'archive_item', section: 'failed_attempts', id: item.id }])
          }}
          archiving={isPending}
        />
      ))}
    </SectionCard>
  )
}
