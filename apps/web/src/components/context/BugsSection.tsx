import { useState } from 'react'
import type { Bug } from '@/api/hooks'
import { ItemRow } from '@/components/context/ItemRow'
import { SectionCard } from '@/components/context/SectionCard'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { useContextCommit } from '@/lib/use-context-commit'

const STATUSES = ['open', 'resolved', 'wontfix'] as const
const SEVERITIES = ['critical', 'high', 'medium', 'low'] as const

function AddBugForm({ projectId, version, onDone }: { projectId: string; version: number; onDone: () => void }) {
  const [title, setTitle] = useState('')
  const [severity, setSeverity] = useState<(typeof SEVERITIES)[number]>('medium')
  const { run, isPending } = useContextCommit(projectId, version)

  return (
    <form
      className="space-y-3"
      onSubmit={(event) => {
        event.preventDefault()
        run([{ op: 'add_item', section: 'bugs', fields: { title, severity, status: 'open' } }], () => {
          setTitle('')
          setSeverity('medium')
          onDone()
        })
      }}
    >
      <div className="space-y-2">
        <Label htmlFor="bug-title">Title</Label>
        <Input
          id="bug-title"
          required
          value={title}
          onChange={(event) => {
            setTitle(event.target.value)
          }}
        />
      </div>
      <div className="space-y-2">
        <Label>Severity</Label>
        <Select value={severity} onValueChange={(value) => { setSeverity(value as (typeof SEVERITIES)[number]) }}>
          <SelectTrigger className="w-40 capitalize">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {SEVERITIES.map((option) => (
              <SelectItem key={option} value={option} className="capitalize">
                {option}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
      <Button type="submit" size="sm" disabled={isPending}>
        {isPending ? 'Adding…' : 'Add bug'}
      </Button>
    </form>
  )
}

export function BugsSection({ projectId, version, bugs }: { projectId: string; version: number; bugs: Bug[] }) {
  const { run, isPending } = useContextCommit(projectId, version)

  return (
    <SectionCard
      title="Bugs"
      count={bugs.length}
      emptyLabel="No bugs tracked yet."
      addForm={(close) => <AddBugForm projectId={projectId} version={version} onDone={close} />}
    >
      {bugs.map((bug) => (
        <ItemRow
          key={bug.id}
          title={bug.title}
          subtitle={`${bug.severity} severity`}
          status={bug.status}
          statusOptions={STATUSES}
          onStatusChange={(status) => {
            run([{ op: 'set_item_status', section: 'bugs', id: bug.id, status, extra: {} }])
          }}
          onArchive={() => {
            run([{ op: 'archive_item', section: 'bugs', id: bug.id }])
          }}
          archiving={isPending}
        />
      ))}
    </SectionCard>
  )
}
