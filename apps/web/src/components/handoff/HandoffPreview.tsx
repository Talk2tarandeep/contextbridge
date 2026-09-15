import { Copy, Download, Radio } from 'lucide-react'
import ReactMarkdown from 'react-markdown'
import type { HandoffDetail } from '@/api/hooks'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'

export function HandoffPreview({
  handoff,
  onCopy,
  downloadJsonUrl,
  downloadMarkdownUrl,
  isPublished,
  onPublish,
  onUnpublish,
  publishing,
}: {
  handoff: HandoffDetail
  onCopy: () => void
  downloadJsonUrl?: string
  downloadMarkdownUrl?: string
  /** Whether this is the project's currently published-for-MCP handoff. Omit both this and
   * `onPublish` to hide the publish control entirely (e.g. a viewer with no ADMIN permission). */
  isPublished?: boolean
  onPublish?: () => void
  onUnpublish?: () => void
  publishing?: boolean
}) {
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <Badge variant="secondary" className="capitalize">
          {handoff.target}
        </Badge>
        <Badge variant="outline">{handoff.output_token_estimate.value} tokens</Badge>
        {handoff.warnings_overridden ? <Badge variant="destructive">warnings overridden</Badge> : null}
        {isPublished ? <Badge className="bg-emerald-600 text-white">published for MCP</Badge> : null}
      </div>
      <div className="flex flex-wrap gap-2">
        <Button size="sm" variant="outline" onClick={onCopy}>
          <Copy /> Copy
        </Button>
        {downloadJsonUrl ? (
          <Button asChild size="sm" variant="outline">
            <a href={downloadJsonUrl} download>
              <Download /> JSON
            </a>
          </Button>
        ) : null}
        {downloadMarkdownUrl ? (
          <Button asChild size="sm" variant="outline">
            <a href={downloadMarkdownUrl} download>
              <Download /> Markdown
            </a>
          </Button>
        ) : null}
        {onPublish && !isPublished ? (
          <Button size="sm" variant="outline" disabled={publishing} onClick={onPublish}>
            <Radio /> {publishing ? 'Publishing…' : 'Publish for MCP'}
          </Button>
        ) : null}
        {onUnpublish && isPublished ? (
          <Button size="sm" variant="outline" disabled={publishing} onClick={onUnpublish}>
            <Radio /> {publishing ? 'Unpublishing…' : 'Unpublish'}
          </Button>
        ) : null}
      </div>
      <div className="max-w-none space-y-3 rounded-md border p-4 text-sm leading-relaxed [&_code]:rounded [&_code]:bg-muted [&_code]:px-1 [&_code]:py-0.5 [&_h1]:text-lg [&_h1]:font-semibold [&_h2]:text-base [&_h2]:font-semibold [&_pre]:overflow-x-auto [&_pre]:rounded-md [&_pre]:bg-muted [&_pre]:p-3 [&_ul]:list-disc [&_ul]:pl-5">
        <ReactMarkdown>{handoff.content_markdown}</ReactMarkdown>
      </div>
    </div>
  )
}
