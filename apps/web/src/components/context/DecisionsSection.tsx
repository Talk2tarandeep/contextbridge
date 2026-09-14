import { useState } from 'react'
import type { Decision } from '@/api/hooks'
import { ItemRow } from '@/components/context/ItemRow'
import { SectionCard } from '@/components/context/SectionCard'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { useContextCommit } from '@/lib/use-context-commit'

const STATUSES = ['active', 'superseded', 'reverted'] as const

function AddDecisionForm({ projectId, version, onDone }: { projectId: string; version: number; onDone: () => void }) {
  const [key, setKey] = useState('')
  const [decision, setDecision] = useState('')
  const [reason, setReason] = useState('')
  const { run, isPending } = useContextCommit(projectId, version)

  return (
    <form
      className="space-y-3"
      onSubmit={(event) => {
        event.preventDefault()
        run(
          [{ op: 'add_item', section: 'decisions', fields: { key, decision, reason: reason || undefined } }],
          () => {
            setKey('')
            setDecision('')
            setReason('')
            onDone()
          },
        )
      }}
    >
      <div className="space-y-2">
        <Label htmlFor="decision-key">Key</Label>
        <Input
          id="decision-key"
          required
          value={key}
          onChange={(event) => {
            setKey(event.target.value)
          }}
        />
      </div>
      <div className="space-y-2">
        <Label htmlFor="decision-value">Decision</Label>
        <Textarea
          id="decision-value"
          required
          value={decision}
          onChange={(event) => {
            setDecision(event.target.value)
          }}
        />
      </div>
      <div className="space-y-2">
        <Label htmlFor="decision-reason">Reason (optional)</Label>
        <Textarea
          id="decision-reason"
          value={reason}
          onChange={(event) => {
            setReason(event.target.value)
          }}
        />
      </div>
      <Button type="submit" size="sm" disabled={isPending}>
        {isPending ? 'Adding…' : 'Add decision'}
      </Button>
    </form>
  )
}

export function DecisionsSection({
  projectId,
  version,
  decisions,
}: {
  projectId: string
  version: number
  decisions: Decision[]
}) {
  const { run, isPending } = useContextCommit(projectId, version)

  return (
    <SectionCard
      title="Decisions"
      count={decisions.length}
      emptyLabel="No decisions recorded yet."
      addForm={(close) => <AddDecisionForm projectId={projectId} version={version} onDone={close} />}
    >
      {decisions.map((item) => (
        <ItemRow
          key={item.id}
          title={item.key}
          subtitle={item.value_norm}
          status={item.status}
          statusOptions={STATUSES}
          onStatusChange={(status) => {
            run([{ op: 'set_item_status', section: 'decisions', id: item.id, status, extra: {} }])
          }}
          onArchive={() => {
            run([{ op: 'archive_item', section: 'decisions', id: item.id }])
          }}
          archiving={isPending}
        />
      ))}
    </SectionCard>
  )
}
