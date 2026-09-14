import { useState } from 'react'
import type { TechStackItem } from '@/api/hooks'
import { ItemRow } from '@/components/context/ItemRow'
import { SectionCard } from '@/components/context/SectionCard'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { useContextCommit } from '@/lib/use-context-commit'

const CATEGORIES = [
  'language',
  'framework',
  'database',
  'infrastructure',
  'library',
  'tool',
  'service',
  'other',
] as const

function AddTechForm({ projectId, version, onDone }: { projectId: string; version: number; onDone: () => void }) {
  const [name, setName] = useState('')
  const [category, setCategory] = useState<(typeof CATEGORIES)[number]>('library')
  const [itemVersion, setItemVersion] = useState('')
  const { run, isPending } = useContextCommit(projectId, version)

  return (
    <form
      className="space-y-3"
      onSubmit={(event) => {
        event.preventDefault()
        run(
          [{ op: 'add_item', section: 'tech_stack', fields: { name, category, version: itemVersion || undefined } }],
          () => {
            setName('')
            setCategory('library')
            setItemVersion('')
            onDone()
          },
        )
      }}
    >
      <div className="space-y-2">
        <Label htmlFor="tech-name">Name</Label>
        <Input
          id="tech-name"
          required
          value={name}
          onChange={(event) => {
            setName(event.target.value)
          }}
        />
      </div>
      <div className="space-y-2">
        <Label>Category</Label>
        <Select value={category} onValueChange={(value) => { setCategory(value as (typeof CATEGORIES)[number]) }}>
          <SelectTrigger className="w-40 capitalize">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {CATEGORIES.map((option) => (
              <SelectItem key={option} value={option} className="capitalize">
                {option}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
      <div className="space-y-2">
        <Label htmlFor="tech-version">Version (optional)</Label>
        <Input
          id="tech-version"
          value={itemVersion}
          onChange={(event) => {
            setItemVersion(event.target.value)
          }}
        />
      </div>
      <Button type="submit" size="sm" disabled={isPending}>
        {isPending ? 'Adding…' : 'Add tech'}
      </Button>
    </form>
  )
}

export function TechStackSection({
  projectId,
  version,
  items,
}: {
  projectId: string
  version: number
  items: TechStackItem[]
}) {
  const { run, isPending } = useContextCommit(projectId, version)

  return (
    <SectionCard
      title="Tech Stack"
      count={items.length}
      emptyLabel="No tech stack items yet."
      addForm={(close) => <AddTechForm projectId={projectId} version={version} onDone={close} />}
    >
      {items.map((item) => (
        <ItemRow
          key={item.id}
          title={item.name}
          subtitle={`${item.category}${item.version ? ` · ${item.version}` : ''}`}
          onArchive={() => {
            run([{ op: 'archive_item', section: 'tech_stack', id: item.id }])
          }}
          archiving={isPending}
        />
      ))}
    </SectionCard>
  )
}
