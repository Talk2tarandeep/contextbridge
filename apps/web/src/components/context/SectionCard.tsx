import { Plus } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { EmptyState } from '@/components/EmptyState'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'

/** The shared shell every context section uses: a card with a count, a list (or an empty state),
 * and a toggleable "add" form slot. */
export function SectionCard({
  title,
  count,
  emptyLabel,
  children,
  addForm,
}: {
  title: string
  count: number
  emptyLabel: string
  children: ReactNode
  addForm: (close: () => void) => ReactNode
}) {
  const [adding, setAdding] = useState(false)

  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between">
        <CardTitle>
          {title} <span className="font-normal text-muted-foreground">({count})</span>
        </CardTitle>
        <Button
          size="sm"
          variant="outline"
          onClick={() => {
            setAdding((value) => !value)
          }}
        >
          <Plus /> Add
        </Button>
      </CardHeader>
      <CardContent className="space-y-4">
        {adding ? (
          <div className="rounded-md border bg-muted/30 p-4">
            {addForm(() => {
              setAdding(false)
            })}
          </div>
        ) : null}
        {count === 0 ? <EmptyState title={emptyLabel} /> : <div className="space-y-2">{children}</div>}
      </CardContent>
    </Card>
  )
}
