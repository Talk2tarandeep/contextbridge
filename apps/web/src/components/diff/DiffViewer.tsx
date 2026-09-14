import type { ContextDiff } from '@/api/hooks'
import { EmptyState } from '@/components/EmptyState'
import { Badge } from '@/components/ui/badge'

function stringify(value: unknown): string {
  if (value === null || value === undefined) return '—'
  if (typeof value === 'string') return value
  return JSON.stringify(value)
}

function SectionBlock({ name, added, removed, modified }: {
  name: string
  added: string[]
  removed: string[]
  modified: { id: string; changed_fields?: { field: string; before: unknown; after: unknown }[]; status_change?: [string, string] | null }[]
}) {
  return (
    <div className="space-y-2 rounded-md border p-3">
      <h3 className="text-sm font-semibold capitalize">{name.replaceAll('_', ' ')}</h3>
      {added.length > 0 ? (
        <ul className="space-y-1">
          {added.map((id) => (
            <li key={id} className="flex items-center gap-2 text-sm">
              <Badge className="bg-emerald-600 text-white">added</Badge>
              <span className="font-mono text-xs text-muted-foreground">{id}</span>
            </li>
          ))}
        </ul>
      ) : null}
      {removed.length > 0 ? (
        <ul className="space-y-1">
          {removed.map((id) => (
            <li key={id} className="flex items-center gap-2 text-sm">
              <Badge variant="destructive">removed</Badge>
              <span className="font-mono text-xs text-muted-foreground">{id}</span>
            </li>
          ))}
        </ul>
      ) : null}
      {modified.map((item) => (
        <div key={item.id} className="space-y-1">
          <div className="flex items-center gap-2 text-sm">
            <Badge variant="secondary">modified</Badge>
            <span className="font-mono text-xs text-muted-foreground">{item.id}</span>
          </div>
          {item.status_change ? (
            <p className="pl-1 text-xs text-muted-foreground">
              status: {item.status_change[0]} → {item.status_change[1]}
            </p>
          ) : null}
          {(item.changed_fields ?? []).map((change) => (
            <p key={change.field} className="pl-1 text-xs text-muted-foreground">
              {change.field}: <span className="line-through">{stringify(change.before)}</span> →{' '}
              {stringify(change.after)}
            </p>
          ))}
        </div>
      ))}
    </div>
  )
}

export function DiffViewer({ diff }: { diff: ContextDiff }) {
  const sectionEntries = Object.entries(diff.sections).filter(
    ([, section]) =>
      (section.added?.length ?? 0) > 0 || (section.removed?.length ?? 0) > 0 || (section.modified?.length ?? 0) > 0,
  )
  const documentEntries = Object.entries(diff.documents).filter(([, doc]) => doc.status !== 'unchanged')

  if (sectionEntries.length === 0 && documentEntries.length === 0) {
    return <EmptyState title="No changes between these versions." />
  }

  return (
    <div className="space-y-3">
      {documentEntries.map(([name, doc]) => (
        <div key={name} className="space-y-1 rounded-md border p-3">
          <h3 className="text-sm font-semibold capitalize">{name}</h3>
          <Badge variant="secondary">{doc.status}</Badge>
          <p className="pl-1 text-xs text-muted-foreground">
            <span className="line-through">{stringify(doc.before)}</span> → {stringify(doc.after)}
          </p>
        </div>
      ))}
      {sectionEntries.map(([name, section]) => (
        <SectionBlock
          key={name}
          name={name}
          added={section.added ?? []}
          removed={section.removed ?? []}
          modified={section.modified ?? []}
        />
      ))}
    </div>
  )
}
