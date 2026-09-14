import type { HandoffDetail, HandoffTarget, ValidationResult } from '@/api/hooks'
import { HandoffPreview } from '@/components/handoff/HandoffPreview'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'

const TARGETS: readonly HandoffTarget[] = ['claude', 'chatgpt', 'gemini', 'cursor', 'generic']

function severityVariant(severity: string): 'default' | 'destructive' | 'secondary' {
  if (severity === 'blocking') return 'destructive'
  if (severity === 'warning') return 'secondary'
  return 'default'
}

/** Target select → validate → (optionally override warnings) → create. Once a handoff has been
 * created, hands off to `HandoffPreview` for the Copy/Download view. */
export function HandoffWizard({
  target,
  onTargetChange,
  budgetTokens,
  onBudgetChange,
  onValidate,
  validating,
  validation,
  overrideWarnings,
  onOverrideWarningsChange,
  onCreate,
  creating,
  handoff,
  onCopy,
  downloadJsonUrl,
  downloadMarkdownUrl,
}: {
  target: HandoffTarget
  onTargetChange: (target: HandoffTarget) => void
  budgetTokens?: number
  onBudgetChange: (value?: number) => void
  onValidate: () => void
  validating: boolean
  validation?: ValidationResult
  overrideWarnings: boolean
  onOverrideWarningsChange: (value: boolean) => void
  onCreate: () => void
  creating: boolean
  handoff?: HandoffDetail
  onCopy: () => void
  downloadJsonUrl?: string
  downloadMarkdownUrl?: string
}) {
  if (handoff) {
    return (
      <HandoffPreview
        handoff={handoff}
        onCopy={onCopy}
        downloadJsonUrl={downloadJsonUrl}
        downloadMarkdownUrl={downloadMarkdownUrl}
      />
    )
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-4">
        <div className="space-y-2">
          <Label>Target</Label>
          <Select value={target} onValueChange={(value) => { onTargetChange(value as HandoffTarget) }}>
            <SelectTrigger className="w-40 capitalize">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {TARGETS.map((option) => (
                <SelectItem key={option} value={option} className="capitalize">
                  {option}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="space-y-2">
          <Label htmlFor="handoff-budget">Token budget (optional)</Label>
          <Input
            id="handoff-budget"
            type="number"
            min={1}
            className="w-40"
            value={budgetTokens ?? ''}
            onChange={(event) => {
              const value = event.target.value
              onBudgetChange(value === '' ? undefined : Number(value))
            }}
          />
        </div>
        <Button variant="outline" disabled={validating} onClick={onValidate}>
          {validating ? 'Validating…' : 'Validate'}
        </Button>
      </div>

      {validation ? (
        <div className="space-y-2">
          {validation.checks.map((check) => (
            <div key={check.id} className="flex items-start gap-2 rounded-md border p-2 text-sm">
              <Badge variant={check.passed ? 'outline' : severityVariant(check.severity)}>
                {check.passed ? 'ok' : check.severity}
              </Badge>
              <p>{check.message}</p>
            </div>
          ))}

          {validation.has_warnings && !validation.ok ? (
            <label className="flex items-center gap-2 text-sm">
              <Checkbox
                checked={overrideWarnings}
                onCheckedChange={(value) => {
                  onOverrideWarningsChange(value === true)
                }}
              />
              Create anyway, despite the warnings above
            </label>
          ) : null}

          <Button disabled={creating || (!validation.ok && !overrideWarnings)} onClick={onCreate}>
            {creating ? 'Creating…' : 'Create handoff'}
          </Button>
        </div>
      ) : null}
    </div>
  )
}
