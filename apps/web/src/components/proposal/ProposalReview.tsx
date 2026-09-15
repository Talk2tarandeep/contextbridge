import { useState } from 'react'
import type { ProposalView, ProposedChange } from '@/api/hooks'
import { EmptyState } from '@/components/EmptyState'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Textarea } from '@/components/ui/textarea'

function summarizeChange(change: ProposedChange): string {
  const after = change.after
  const text =
    (typeof after.title === 'string' && after.title) ||
    (typeof after.text === 'string' && after.text) ||
    (typeof after.decision === 'string' && after.decision) ||
    (typeof after.name === 'string' && after.name) ||
    (typeof after.path === 'string' && after.path) ||
    (typeof after.attempt === 'string' && after.attempt) ||
    change.fingerprint
  return `${change.section}: ${text}`
}

function ChangeRow({
  change,
  checked,
  onCheckedChange,
  checkLabel,
}: {
  change: ProposedChange
  checked?: boolean
  onCheckedChange?: (checked: boolean) => void
  checkLabel: string
}) {
  return (
    <div className="rounded-md border p-3">
      <div className="flex items-start gap-3">
        {onCheckedChange ? (
          <Checkbox
            checked={checked}
            aria-label={checkLabel}
            onCheckedChange={(value) => {
              onCheckedChange(value === true)
            }}
          />
        ) : null}
        <div className="min-w-0 flex-1 space-y-1">
          <p className="text-sm font-medium">{summarizeChange(change)}</p>
          <p className="text-xs text-muted-foreground">{change.message}</p>
          {change.evidence ? (
            <blockquote className="border-l-2 pl-2 text-xs text-muted-foreground italic">
              “{change.evidence.quote}”
            </blockquote>
          ) : null}
        </div>
        <Badge variant="outline">{change.reason_code}</Badge>
      </div>
    </div>
  )
}

export function ProposalReview({
  proposal,
  onApply,
  onReject,
  applying,
  rejecting,
}: {
  proposal: ProposalView
  onApply: (selectedChangeIds: string[], releasedQuarantineIds: string[]) => void
  onReject: (note?: string) => void
  applying: boolean
  rejecting: boolean
}) {
  const auto = proposal.changes.filter((change) => change.cls === 'AUTO')
  const review = proposal.changes.filter((change) => change.cls === 'REVIEW')
  // CONFLICT changes can never go in `selected_change_ids` (the API rejects that outright) - they
  // are always recorded as a `conflicts` row when the proposal is applied, resolved afterward on
  // the Conflicts page (PLAN §9.8-9.9). Shown here only so the reviewer knows they exist.
  const conflicts = proposal.changes.filter((change) => change.cls === 'CONFLICT')
  const quarantine = proposal.changes.filter((change) => change.cls === 'QUARANTINE')
  const skip = proposal.changes.filter((change) => change.cls === 'SKIP')

  const [selected, setSelected] = useState<Set<string>>(() => new Set(auto.map((change) => change.id)))
  const [released, setReleased] = useState<Set<string>>(new Set())
  const [rejectNote, setRejectNote] = useState('')
  const [rejecting_, setShowReject] = useState(false)

  const isDecided = proposal.status !== 'pending'

  function toggle(set: Set<string>, id: string, on: boolean): Set<string> {
    const next = new Set(set)
    if (on) next.add(id)
    else next.delete(id)
    return next
  }

  if (proposal.changes.length === 0) {
    return (
      <EmptyState
        title="Nothing to review."
        description="No context changes were found in this import."
        action={
          !isDecided ? (
            <Button
              variant="outline"
              disabled={rejecting}
              onClick={() => {
                onReject(undefined)
              }}
            >
              {rejecting ? 'Dismissing…' : 'Dismiss'}
            </Button>
          ) : undefined
        }
      />
    )
  }

  return (
    <div className="space-y-6">
      {auto.length > 0 ? (
        <section className="space-y-2">
          <h3 className="text-sm font-semibold">Auto-merged ({auto.length})</h3>
          <div className="space-y-2">
            {auto.map((change) => (
              <ChangeRow key={change.id} change={change} checkLabel="Included automatically" />
            ))}
          </div>
        </section>
      ) : null}

      {review.length > 0 ? (
        <section className="space-y-2">
          <h3 className="text-sm font-semibold">Needs review ({review.length})</h3>
          <div className="space-y-2">
            {review.map((change) => (
              <ChangeRow
                key={change.id}
                change={change}
                checkLabel="Include this change"
                checked={selected.has(change.id)}
                onCheckedChange={(on) => {
                  if (isDecided) return
                  setSelected((prev) => toggle(prev, change.id, on))
                }}
              />
            ))}
          </div>
        </section>
      ) : null}

      {conflicts.length > 0 ? (
        <section className="space-y-2">
          <h3 className="text-sm font-semibold">Conflicts with what's already recorded ({conflicts.length})</h3>
          <p className="text-xs text-muted-foreground">
            {isDecided
              ? 'These were recorded as conflicts - resolve them on the Conflicts page.'
              : "Applying will record these as conflicts, to resolve afterward on the Conflicts page - nothing here is overwritten automatically."}
          </p>
          <div className="space-y-2">
            {conflicts.map((change) => (
              <ChangeRow key={change.id} change={change} checkLabel="Recorded as a conflict" />
            ))}
          </div>
        </section>
      ) : null}

      {quarantine.length > 0 ? (
        <section className="space-y-2">
          <h3 className="text-sm font-semibold text-destructive">Quarantined ({quarantine.length})</h3>
          <p className="text-xs text-muted-foreground">
            Flagged for a possible prompt injection or secret. Release only if you've checked it yourself.
          </p>
          <div className="space-y-2">
            {quarantine.map((change) => (
              <ChangeRow
                key={change.id}
                change={change}
                checkLabel="Release and include this change"
                checked={released.has(change.id)}
                onCheckedChange={(on) => {
                  if (isDecided) return
                  setReleased((prev) => toggle(prev, change.id, on))
                  setSelected((prev) => toggle(prev, change.id, on))
                }}
              />
            ))}
          </div>
        </section>
      ) : null}

      {skip.length > 0 ? (
        <section className="space-y-2">
          <h3 className="text-sm font-semibold text-muted-foreground">Skipped, likely duplicates ({skip.length})</h3>
          <div className="space-y-2">
            {skip.map((change) => (
              <ChangeRow key={change.id} change={change} checkLabel="Skipped" />
            ))}
          </div>
        </section>
      ) : null}

      {!isDecided ? (
        <div className="space-y-3 border-t pt-4">
          {rejecting_ ? (
            <div className="space-y-2">
              <Textarea
                placeholder="Why reject? (optional)"
                value={rejectNote}
                onChange={(event) => {
                  setRejectNote(event.target.value)
                }}
              />
              <div className="flex gap-2">
                <Button
                  variant="destructive"
                  disabled={rejecting}
                  onClick={() => {
                    onReject(rejectNote || undefined)
                  }}
                >
                  {rejecting ? 'Rejecting…' : 'Confirm reject'}
                </Button>
                <Button
                  variant="ghost"
                  onClick={() => {
                    setShowReject(false)
                  }}
                >
                  Cancel
                </Button>
              </div>
            </div>
          ) : (
            <div className="flex gap-2">
              <Button
                disabled={applying}
                onClick={() => {
                  onApply([...selected], [...released])
                }}
              >
                {applying ? 'Applying…' : `Apply (${selected.size})`}
              </Button>
              <Button
                variant="outline"
                onClick={() => {
                  setShowReject(true)
                }}
              >
                Reject
              </Button>
            </div>
          )}
        </div>
      ) : (
        <p className="border-t pt-4 text-sm text-muted-foreground">
          This proposal is <span className="font-medium">{proposal.status.replaceAll('_', ' ')}</span>.
        </p>
      )}
    </div>
  )
}
