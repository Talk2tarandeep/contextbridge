import { Copy, Download } from 'lucide-react'
import ReactMarkdown from 'react-markdown'
import type { HandoffDetail } from '@/api/hooks'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'

export function HandoffPreview({
  handoff,
  onCopy,
  downloadJsonUrl,
  downloadMarkdownUrl,
}: {
  handoff: HandoffDetail
  onCopy: () => void
  downloadJsonUrl?: string
  downloadMarkdownUrl?: string
}) {
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <Badge variant="secondary" className="capitalize">
          {handoff.target}
        </Badge>
        <Badge variant="outline">{handoff.output_token_estimate.value} tokens</Badge>
        {handoff.warnings_overridden ? <Badge variant="destructive">warnings overridden</Badge> : null}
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
      </div>
      <div className="max-w-none space-y-3 rounded-md border p-4 text-sm leading-relaxed [&_code]:rounded [&_code]:bg-muted [&_code]:px-1 [&_code]:py-0.5 [&_h1]:text-lg [&_h1]:font-semibold [&_h2]:text-base [&_h2]:font-semibold [&_pre]:overflow-x-auto [&_pre]:rounded-md [&_pre]:bg-muted [&_pre]:p-3 [&_ul]:list-disc [&_ul]:pl-5">
        <ReactMarkdown>{handoff.content_markdown}</ReactMarkdown>
      </div>
    </div>
  )
}
