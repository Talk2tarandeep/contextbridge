import { useState } from 'react'
import type { Task } from '@/api/hooks'
import { ItemRow } from '@/components/context/ItemRow'
import { SectionCard } from '@/components/context/SectionCard'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { useContextCommit } from '@/lib/use-context-commit'

const STATUSES = ['pending', 'active', 'blocked', 'done', 'dropped'] as const

function AddTaskForm({ projectId, version, onDone }: { projectId: string; version: number; onDone: () => void }) {
  const [title, setTitle] = useState('')
  const [status, setStatus] = useState<(typeof STATUSES)[number]>('pending')
  const { run, isPending } = useContextCommit(projectId, version)

  return (
    <form
      className="space-y-3"
      onSubmit={(event) => {
        event.preventDefault()
        run([{ op: 'add_item', section: 'tasks', fields: { title, status } }], () => {
          setTitle('')
          setStatus('pending')
          onDone()
        })
      }}
    >
      <div className="space-y-2">
        <Label htmlFor="task-title">Title</Label>
        <Input
          id="task-title"
          required
          value={title}
          onChange={(event) => {
            setTitle(event.target.value)
          }}
        />
      </div>
      <div className="space-y-2">
        <Label>Status</Label>
        <Select value={status} onValueChange={(value) => { setStatus(value as (typeof STATUSES)[number]) }}>
          <SelectTrigger className="w-40 capitalize">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {STATUSES.map((option) => (
              <SelectItem key={option} value={option} className="capitalize">
                {option}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
      <Button type="submit" size="sm" disabled={isPending}>
        {isPending ? 'Adding…' : 'Add task'}
      </Button>
    </form>
  )
}

export function TasksSection({ projectId, version, tasks }: { projectId: string; version: number; tasks: Task[] }) {
  const { run, isPending } = useContextCommit(projectId, version)

  return (
    <SectionCard
      title="Tasks"
      count={tasks.length}
      emptyLabel="No tasks yet."
      addForm={(close) => <AddTaskForm projectId={projectId} version={version} onDone={close} />}
    >
      {tasks.map((task) => (
        <ItemRow
          key={task.id}
          title={task.title}
          subtitle={task.status === 'blocked' ? task.blocked_reason : task.description}
          status={task.status}
          statusOptions={STATUSES}
          onStatusChange={(status) => {
            const extra = status === 'blocked' ? { blocked_reason: 'Blocked from the context page.' } : {}
            run([{ op: 'set_item_status', section: 'tasks', id: task.id, status, extra }])
          }}
          onArchive={() => {
            run([{ op: 'archive_item', section: 'tasks', id: task.id }])
          }}
          archiving={isPending}
        />
      ))}
    </SectionCard>
  )
}
