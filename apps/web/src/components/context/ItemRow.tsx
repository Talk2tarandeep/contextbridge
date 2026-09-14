import { Archive } from 'lucide-react'
import type { ReactNode } from 'react'
import { Button } from '@/components/ui/button'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'

/** One item's row: title/subtitle, an optional quick-status `<Select>`, and an archive button.
 * This is the "inline edit" PLAN §17 asks for — full re-editing of an existing item's other
 * fields is left for a later phase; status and archive cover the common cases. */
export function ItemRow({
  title,
  subtitle,
  status,
  statusOptions,
  onStatusChange,
  onArchive,
  archiving,
}: {
  title: string
  subtitle?: ReactNode
  status?: string
  statusOptions?: readonly string[]
  onStatusChange?: (status: string) => void
  onArchive: () => void
  archiving: boolean
}) {
  return (
    <div className="flex items-start justify-between gap-3 rounded-md border p-3">
      <div className="min-w-0 space-y-0.5">
        <p className="truncate text-sm font-medium">{title}</p>
        {subtitle ? <div className="text-xs text-muted-foreground">{subtitle}</div> : null}
      </div>
      <div className="flex shrink-0 items-center gap-2">
        {status && statusOptions && onStatusChange ? (
          <Select value={status} onValueChange={onStatusChange}>
            <SelectTrigger size="sm" className="w-32 capitalize">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {statusOptions.map((option) => (
                <SelectItem key={option} value={option} className="capitalize">
                  {option}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        ) : null}
        <Button size="icon" variant="ghost" aria-label="Archive" disabled={archiving} onClick={onArchive}>
          <Archive className="size-4" />
        </Button>
      </div>
    </div>
  )
}
