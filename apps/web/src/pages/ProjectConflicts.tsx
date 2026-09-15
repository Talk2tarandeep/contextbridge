import { ShieldAlert } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { useConflicts, useResolveConflict } from '@/api/hooks'
import { ConflictCard } from '@/components/conflicts/ConflictCard'
import { EmptyState } from '@/components/EmptyState'
import { ErrorState } from '@/components/ErrorState'
import { LoadingState } from '@/components/LoadingState'
import { Button } from '@/components/ui/button'
import { useProjectOutlet } from '@/lib/project-outlet'

const FILTERS = ['unresolved', 'kept_existing', 'accepted_incoming', 'custom', 'dismissed', 'all'] as const
type Filter = (typeof FILTERS)[number]

export default function ProjectConflicts() {
  const { project } = useProjectOutlet()
  const [filter, setFilter] = useState<Filter>('unresolved')
  const conflicts = useConflicts(project.id, filter === 'all' ? undefined : filter)
  const resolve = useResolveConflict(project.id)

  if (conflicts.isPending) return <LoadingState rows={3} />
  if (conflicts.isError) return <ErrorState error={conflicts.error} title="Couldn't load conflicts" />

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Conflicts</h1>
        <p className="text-sm text-muted-foreground">
          Incoming content that contradicts what's already recorded (PLAN §9.9). Nothing here was applied
          automatically.
        </p>
      </div>

      <div className="flex flex-wrap gap-1.5">
        {FILTERS.map((option) => (
          <Button
            key={option}
            size="sm"
            variant={filter === option ? 'default' : 'outline'}
            onClick={() => {
              setFilter(option)
            }}
          >
            {option.replaceAll('_', ' ')}
          </Button>
        ))}
      </div>

      {conflicts.data.length === 0 ? (
        <EmptyState
          icon={ShieldAlert}
          title="No conflicts"
          description={filter === 'unresolved' ? "Nothing is waiting for a decision." : `No ${filter.replaceAll('_', ' ')} conflicts.`}
        />
      ) : (
        <div className="space-y-4">
          {conflicts.data.map((conflict) => (
            <ConflictCard
              key={conflict.id}
              conflict={conflict}
              resolving={resolve.isPending}
              onResolve={(choice, customValue) => {
                resolve.mutate(
                  { conflictId: conflict.id, choice, custom_value: customValue },
                  {
                    onSuccess: () => {
                      toast.success('Conflict resolved.')
                    },
                    onError: (error) => {
                      toast.error(error instanceof Error ? error.message : 'Could not resolve this conflict.')
                    },
                  },
                )
              }}
            />
          ))}
        </div>
      )}
    </div>
  )
}
