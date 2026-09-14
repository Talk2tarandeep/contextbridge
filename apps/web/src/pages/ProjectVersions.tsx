import { useState } from 'react'
import { toast } from 'sonner'
import { useDiff, useRestore, useVersions } from '@/api/hooks'
import { DiffViewer } from '@/components/diff/DiffViewer'
import { EmptyState } from '@/components/EmptyState'
import { ErrorState } from '@/components/ErrorState'
import { LoadingState } from '@/components/LoadingState'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { useProjectOutlet } from '@/lib/project-outlet'

export default function ProjectVersions() {
  const { project } = useProjectOutlet()
  const versions = useVersions(project.id)
  const [from, setFrom] = useState<number | undefined>(undefined)
  const [to, setTo] = useState<number | undefined>(undefined)
  const restore = useRestore(project.id)

  const sorted = [...(versions.data ?? [])].sort((a, b) => b.version - a.version)
  const effectiveTo = to ?? sorted[0]?.version
  const effectiveFrom = from ?? sorted[1]?.version
  const diff = useDiff(project.id, effectiveFrom, effectiveTo)

  if (versions.isPending) return <LoadingState rows={5} />
  if (versions.isError) return <ErrorState error={versions.error} title="Couldn't load versions" />
  if (sorted.length === 0) return <EmptyState title="No versions yet." />

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Versions</h1>
        <p className="text-sm text-muted-foreground">{sorted.length} total</p>
      </div>

      <div className="space-y-2">
        {sorted.map((meta) => (
          <Card key={meta.version}>
            <CardContent className="flex items-center justify-between py-3">
              <div className="space-y-0.5">
                <p className="text-sm font-medium">
                  v{meta.version}
                  {meta.version === sorted[0]?.version ? ' (current)' : ''}
                </p>
                <p className="text-xs text-muted-foreground">
                  {meta.message ?? 'No message'} · {meta.source_kind} · {new Date(meta.created_at).toLocaleString()}
                </p>
              </div>
              {meta.version !== sorted[0]?.version ? (
                <Button
                  size="sm"
                  variant="outline"
                  disabled={restore.isPending}
                  onClick={() => {
                    restore.mutate(meta.version, {
                      onSuccess: () => {
                        toast.success(`Restored to v${String(meta.version)}.`)
                      },
                      onError: (error) => {
                        toast.error(error instanceof Error ? error.message : 'Could not restore this version.')
                      },
                    })
                  }}
                >
                  Restore
                </Button>
              ) : null}
            </CardContent>
          </Card>
        ))}
      </div>

      {sorted.length >= 2 ? (
        <div className="space-y-3">
          <h2 className="text-lg font-semibold tracking-tight">Compare</h2>
          <div className="flex items-center gap-3">
            <Select
              value={effectiveFrom !== undefined ? String(effectiveFrom) : undefined}
              onValueChange={(value) => { setFrom(Number(value)) }}
            >
              <SelectTrigger className="w-28"><SelectValue placeholder="From" /></SelectTrigger>
              <SelectContent>
                {sorted.map((meta) => (
                  <SelectItem key={meta.version} value={String(meta.version)}>
                    v{meta.version}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <span className="text-sm text-muted-foreground">to</span>
            <Select
              value={effectiveTo !== undefined ? String(effectiveTo) : undefined}
              onValueChange={(value) => { setTo(Number(value)) }}
            >
              <SelectTrigger className="w-28"><SelectValue placeholder="To" /></SelectTrigger>
              <SelectContent>
                {sorted.map((meta) => (
                  <SelectItem key={meta.version} value={String(meta.version)}>
                    v{meta.version}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          {diff.isPending ? <LoadingState rows={3} /> : null}
          {diff.isError ? <ErrorState error={diff.error} title="Couldn't load the diff" /> : null}
          {diff.data ? <DiffViewer diff={diff.data} /> : null}
        </div>
      ) : null}
    </div>
  )
}
