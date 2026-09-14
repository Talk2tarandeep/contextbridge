import { Skeleton } from '@/components/ui/skeleton'

export function LoadingState({ rows = 3, className }: { rows?: number; className?: string }) {
  return (
    <div className={className ?? 'space-y-3'} aria-busy="true" aria-label="Loading">
      {Array.from({ length: rows }, (_, index) => (
        <Skeleton key={`skeleton-row-${String(index)}`} className="h-12 w-full" />
      ))}
    </div>
  )
}
