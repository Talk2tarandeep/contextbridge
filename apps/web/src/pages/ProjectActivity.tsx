import { GitCommitHorizontal, User } from 'lucide-react'
import {
  useAuditLog,
  useSessions,
  useVersions,
  type SessionSummary,
  type VersionMeta,
} from '@/api/hooks'
import { EmptyState } from '@/components/EmptyState'
import { ErrorState } from '@/components/ErrorState'
import { LoadingState } from '@/components/LoadingState'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { useProjectOutlet } from '@/lib/project-outlet'

/** PLAN §19 Phase 16 acceptance 3: an owner-only, append-only record of who did what — separate
 * from the timeline above, which is built from versions/sessions every member can already see.
 * A non-owner's `GET .../audit` 404s (PLAN §18.4's "a denial on a project you can see still
 * returns NOT_FOUND" rule applies here too), so this section quietly omits itself rather than
 * showing an alarming error for what is, for a viewer or editor, expected behavior. */
function AuditLogCard({ projectId }: { projectId: string }) {
  const audit = useAuditLog(projectId)
  if (audit.isPending || audit.isError || audit.data.length === 0) return null

  return (
    <Card>
      <CardHeader>
        <CardTitle>Audit log</CardTitle>
        <CardDescription>Sign-ins, token changes, handoffs, exports, and denied access — owner only.</CardDescription>
      </CardHeader>
      <CardContent>
        <ul className="divide-y text-sm">
          {audit.data.map((entry) => (
            <li key={entry.id} className="flex items-center justify-between gap-4 py-2">
              <div className="flex items-center gap-2">
                <Badge variant="outline" className="font-mono text-xs">
                  {entry.action}
                </Badge>
                {entry.entity_type ? (
                  <span className="text-xs text-muted-foreground">
                    {entry.entity_type}
                    {entry.entity_id ? ` · ${entry.entity_id}` : ''}
                  </span>
                ) : null}
              </div>
              <span className="shrink-0 text-xs text-muted-foreground">
                {new Date(entry.occurred_at).toLocaleString()}
              </span>
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  )
}

type TimelineEvent =
  | { kind: 'version'; at: string; version: VersionMeta }
  | { kind: 'session'; at: string; session: SessionSummary }

function buildTimeline(versions: VersionMeta[], sessions: SessionSummary[]): TimelineEvent[] {
  const events: TimelineEvent[] = [
    ...versions.map((version): TimelineEvent => ({ kind: 'version', at: version.created_at, version })),
    ...sessions.map((session): TimelineEvent => ({ kind: 'session', at: session.started_at, session })),
  ]
  return events.sort((a, b) => new Date(b.at).getTime() - new Date(a.at).getTime())
}

/** A multi-agent timeline plus the owner-only audit log (PLAN §17's "Activity", M2 / P). The
 * timeline is built from data every project already has (`GET /versions`, sessions off `GET
 * /context`'s `live`) - what "what happened, and who did it" looked like before Phase 16's
 * durable, per-action audit log (`AuditLogCard` above) existed to answer the "who" part for real. */
export default function ProjectActivity() {
  const { project } = useProjectOutlet()
  const versions = useVersions(project.id)
  const sessions = useSessions(project.id)

  if (versions.isPending || sessions.isPending) return <LoadingState rows={6} />
  if (versions.isError) return <ErrorState error={versions.error} title="Couldn't load versions" />
  if (sessions.isError) return <ErrorState error={sessions.error} title="Couldn't load sessions" />

  const events = buildTimeline(versions.data, sessions.data)

  if (events.length === 0) {
    return <EmptyState title="Nothing has happened yet." description="Versions and agent sessions will show up here." />
  }

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Activity</h1>
        <p className="text-sm text-muted-foreground">Every version and every agent session, in order.</p>
      </div>

      <AuditLogCard projectId={project.id} />

      <ol className="space-y-3 border-l pl-4">
        {events.map((event) => (
          <li key={`${event.kind}:${event.kind === 'version' ? event.version.version : event.session.id}`} className="relative">
            <span className="absolute top-1.5 -left-[21px] size-2.5 rounded-full border-2 border-background bg-muted-foreground" />
            {event.kind === 'version' ? (
              <div className="flex items-start gap-2 text-sm">
                <GitCommitHorizontal className="mt-0.5 size-3.5 shrink-0 text-muted-foreground" />
                <div>
                  <p>
                    <span className="font-medium">v{event.version.version}</span>
                    {event.version.message ? ` — ${event.version.message}` : ''}
                  </p>
                  <p className="text-xs text-muted-foreground">
                    {new Date(event.version.created_at).toLocaleString()} · {event.version.source_kind}
                    {event.version.agent ? (
                      <>
                        {' · '}
                        <Badge variant="outline" className="capitalize">
                          {event.version.agent}
                        </Badge>
                      </>
                    ) : null}
                  </p>
                </div>
              </div>
            ) : (
              <div className="flex items-start gap-2 text-sm">
                <User className="mt-0.5 size-3.5 shrink-0 text-muted-foreground" />
                <div>
                  <p>
                    <Badge variant="outline" className="mr-1.5 capitalize">
                      {event.session.agent}
                    </Badge>
                    {event.session.label}
                  </p>
                  <p className="text-xs text-muted-foreground">
                    {new Date(event.session.started_at).toLocaleString()}
                    {event.session.ended_at ? ` – ${new Date(event.session.ended_at).toLocaleTimeString()}` : ' · in progress'}
                    {event.session.items_added || event.session.items_updated
                      ? ` · +${String(event.session.items_added)} / ~${String(event.session.items_updated)}`
                      : ''}
                  </p>
                  {event.session.summary ? <p className="mt-0.5 text-xs">{event.session.summary}</p> : null}
                </div>
              </div>
            )}
          </li>
        ))}
      </ol>
    </div>
  )
}
