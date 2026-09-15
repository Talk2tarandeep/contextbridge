import { useState } from 'react'
import type { ConflictView } from '@/api/hooks'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/textarea'

function stringify(value: unknown): string {
  if (value === null || value === undefined) return '(not set)'
  if (typeof value === 'string') return value
  return JSON.stringify(value, null, 2)
}

/** Side-by-side existing vs. incoming, with provenance and resolve actions (PLAN §9.9, §17's
 * "conflicts page"). Pure presentation: `onResolve` carries the choice and (for `custom`) the
 * parsed replacement value, so the page owns the mutation and its error handling. */
export function ConflictCard({
  conflict,
  onResolve,
  resolving,
}: {
  conflict: ConflictView
  onResolve: (
    choice: 'keep_existing' | 'accept_incoming' | 'custom',
    customValue?: Record<string, unknown>,
  ) => void
  resolving: boolean
}) {
  const [editingCustom, setEditingCustom] = useState(false)
  const [customText, setCustomText] = useState(() => JSON.stringify(conflict.existing_value ?? {}, null, 2))
  const [customError, setCustomError] = useState<string | null>(null)

  const isResolved = conflict.status !== 'unresolved'

  return (
    <div className="space-y-3 rounded-lg border p-4">
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant="outline" className="capitalize">
              {conflict.kind.replaceAll('_', ' ')}
            </Badge>
            {conflict.entity_key ? (
              <span className="font-mono text-xs text-muted-foreground">{conflict.entity_key}</span>
            ) : null}
          </div>
          {conflict.incoming_evidence ? (
            <blockquote className="mt-2 border-l-2 pl-2 text-xs text-muted-foreground italic">
              “{conflict.incoming_evidence}”
            </blockquote>
          ) : null}
        </div>
        <Badge variant={isResolved ? 'secondary' : 'destructive'} className="shrink-0 capitalize">
          {conflict.status.replaceAll('_', ' ')}
        </Badge>
      </div>

      <div className="grid gap-3 sm:grid-cols-2">
        <div className="space-y-1 rounded-md border bg-muted/30 p-2">
          <p className="text-xs font-medium text-muted-foreground">Existing</p>
          <pre className="overflow-x-auto text-xs whitespace-pre-wrap">{stringify(conflict.existing_value)}</pre>
        </div>
        <div className="space-y-1 rounded-md border bg-muted/30 p-2">
          <p className="text-xs font-medium text-muted-foreground">Incoming</p>
          <pre className="overflow-x-auto text-xs whitespace-pre-wrap">{stringify(conflict.incoming_value)}</pre>
        </div>
      </div>

      {isResolved ? (
        <p className="text-xs text-muted-foreground">
          {conflict.resolution_note ? `${conflict.resolution_note}. ` : ''}
          {conflict.resolved_in_version !== null && conflict.resolved_in_version !== undefined
            ? `Resolved in v${String(conflict.resolved_in_version)}.`
            : null}
        </p>
      ) : editingCustom ? (
        <div className="space-y-2">
          <Textarea
            rows={4}
            value={customText}
            onChange={(event) => {
              setCustomText(event.target.value)
              setCustomError(null)
            }}
            className="font-mono text-xs"
          />
          {customError ? <p className="text-xs text-destructive">{customError}</p> : null}
          <div className="flex gap-2">
            <Button
              size="sm"
              disabled={resolving}
              onClick={() => {
                try {
                  const parsed = JSON.parse(customText) as Record<string, unknown>
                  onResolve('custom', parsed)
                } catch {
                  setCustomError('Not valid JSON.')
                }
              }}
            >
              Save custom value
            </Button>
            <Button
              size="sm"
              variant="ghost"
              onClick={() => {
                setEditingCustom(false)
              }}
            >
              Cancel
            </Button>
          </div>
        </div>
      ) : (
        <div className="flex flex-wrap gap-2">
          <Button
            size="sm"
            variant="outline"
            disabled={resolving}
            onClick={() => {
              onResolve('keep_existing')
            }}
          >
            Keep existing
          </Button>
          <Button
            size="sm"
            disabled={resolving}
            onClick={() => {
              onResolve('accept_incoming')
            }}
          >
            Accept incoming
          </Button>
          <Button
            size="sm"
            variant="ghost"
            disabled={resolving}
            onClick={() => {
              setEditingCustom(true)
            }}
          >
            Edit and resolve
          </Button>
        </div>
      )}
    </div>
  )
}
