import { AlertTriangle } from 'lucide-react'
import { ApiError } from '@/api/client'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'

/** Renders any thrown error as the API's own message plus its request id, per PLAN §17's global
 * "error states showing the API message + request id" requirement. */
export function ErrorState({ error, title = 'Something went wrong' }: { error: unknown; title?: string }) {
  const message =
    error instanceof ApiError ? error.message : error instanceof Error ? error.message : 'Unknown error.'
  const requestId = error instanceof ApiError ? error.requestId : undefined

  return (
    <Alert variant="destructive" role="alert">
      <AlertTriangle className="size-4" aria-hidden="true" />
      <AlertTitle>{title}</AlertTitle>
      <AlertDescription>
        <p>{message}</p>
        {requestId ? <p className="mt-1 font-mono text-xs opacity-70">Request ID: {requestId}</p> : null}
      </AlertDescription>
    </Alert>
  )
}
