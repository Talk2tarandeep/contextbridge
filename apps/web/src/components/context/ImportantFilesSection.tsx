import { useState } from 'react'
import type { ImportantFile } from '@/api/hooks'
import { ItemRow } from '@/components/context/ItemRow'
import { SectionCard } from '@/components/context/SectionCard'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { useContextCommit } from '@/lib/use-context-commit'

function AddFileForm({ projectId, version, onDone }: { projectId: string; version: number; onDone: () => void }) {
  const [path, setPath] = useState('')
  const [purpose, setPurpose] = useState('')
  const { run, isPending } = useContextCommit(projectId, version)

  return (
    <form
      className="space-y-3"
      onSubmit={(event) => {
        event.preventDefault()
        run([{ op: 'add_item', section: 'important_files', fields: { path, purpose: purpose || undefined } }], () => {
          setPath('')
          setPurpose('')
          onDone()
        })
      }}
    >
      <div className="space-y-2">
        <Label htmlFor="file-path">Path</Label>
        <Input
          id="file-path"
          required
          value={path}
          onChange={(event) => {
            setPath(event.target.value)
          }}
        />
      </div>
      <div className="space-y-2">
        <Label htmlFor="file-purpose">Purpose (optional)</Label>
        <Input
          id="file-purpose"
          value={purpose}
          onChange={(event) => {
            setPurpose(event.target.value)
          }}
        />
      </div>
      <Button type="submit" size="sm" disabled={isPending}>
        {isPending ? 'Adding…' : 'Add file'}
      </Button>
    </form>
  )
}

export function ImportantFilesSection({
  projectId,
  version,
  files,
}: {
  projectId: string
  version: number
  files: ImportantFile[]
}) {
  const { run, isPending } = useContextCommit(projectId, version)

  return (
    <SectionCard
      title="Important Files"
      count={files.length}
      emptyLabel="No important files noted yet."
      addForm={(close) => <AddFileForm projectId={projectId} version={version} onDone={close} />}
    >
      {files.map((file) => (
        <ItemRow
          key={file.id}
          title={file.path}
          subtitle={file.purpose}
          onArchive={() => {
            run([{ op: 'archive_item', section: 'important_files', id: file.id }])
          }}
          archiving={isPending}
        />
      ))}
    </SectionCard>
  )
}
