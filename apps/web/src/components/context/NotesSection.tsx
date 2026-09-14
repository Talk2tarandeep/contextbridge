import { useState } from 'react'
import type { ContextOp } from '@/api/hooks'
import { ItemRow } from '@/components/context/ItemRow'
import { SectionCard } from '@/components/context/SectionCard'
import { Button } from '@/components/ui/button'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Textarea } from '@/components/ui/textarea'
import { useContextCommit } from '@/lib/use-context-commit'

type ExtractSection<T> = T extends { section: infer S } ? S : never
type NoteSection = ExtractSection<ContextOp>

interface NoteLike {
  id: string
  text: string
  status: string
  category?: string | null
}

/** Requirements, Constraints, Current State, Next Actions and Preferences all share the same
 * `text` + optional `category` + `status` shape (PLAN §7), so one parameterized component covers
 * all five instead of five near-identical ones. */
export function NotesSection<T extends NoteLike>({
  projectId,
  version,
  title,
  section,
  items,
  statuses,
  categories,
  emptyLabel,
}: {
  projectId: string
  version: number
  title: string
  section: NoteSection
  items: T[]
  statuses: readonly string[]
  categories?: readonly string[]
  emptyLabel: string
}) {
  const { run, isPending } = useContextCommit(projectId, version)

  return (
    <SectionCard
      title={title}
      count={items.length}
      emptyLabel={emptyLabel}
      addForm={(close) => (
        <AddNoteForm
          projectId={projectId}
          version={version}
          section={section}
          categories={categories}
          onDone={close}
        />
      )}
    >
      {items.map((item) => (
        <ItemRow
          key={item.id}
          title={item.text}
          subtitle={item.category ?? undefined}
          status={item.status}
          statusOptions={statuses}
          onStatusChange={(status) => {
            run([{ op: 'set_item_status', section, id: item.id, status, extra: {} }])
          }}
          onArchive={() => {
            run([{ op: 'archive_item', section, id: item.id }])
          }}
          archiving={isPending}
        />
      ))}
    </SectionCard>
  )
}

function AddNoteForm({
  projectId,
  version,
  section,
  categories,
  onDone,
}: {
  projectId: string
  version: number
  section: NoteSection
  categories?: readonly string[]
  onDone: () => void
}) {
  const [text, setText] = useState('')
  const [category, setCategory] = useState<string | undefined>(categories?.[0])
  const { run, isPending } = useContextCommit(projectId, version)

  return (
    <form
      className="space-y-3"
      onSubmit={(event) => {
        event.preventDefault()
        run([{ op: 'add_item', section, fields: { text, category } }], () => {
          setText('')
          setCategory(categories?.[0])
          onDone()
        })
      }}
    >
      <Textarea
        required
        placeholder="Text"
        value={text}
        onChange={(event) => {
          setText(event.target.value)
        }}
      />
      {categories ? (
        <Select value={category} onValueChange={setCategory}>
          <SelectTrigger className="w-48 capitalize">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {categories.map((option) => (
              <SelectItem key={option} value={option} className="capitalize">
                {option.replaceAll('_', ' ')}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      ) : null}
      <Button type="submit" size="sm" disabled={isPending}>
        {isPending ? 'Adding…' : 'Add'}
      </Button>
    </form>
  )
}
