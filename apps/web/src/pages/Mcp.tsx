import { useState } from 'react'
import { toast } from 'sonner'
import { useCreateToken, useProject, useProjects, useRevokeToken, useSetMcpAutoApply, useTokens, type TokenPermission } from '@/api/hooks'
import { ErrorState } from '@/components/ErrorState'
import { LoadingState } from '@/components/LoadingState'
import { TokenTable } from '@/components/tokens/TokenTable'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'

const VERIFIED_CLIENTS = ['claude-code'] as const

function ConfigSnippet({ slug }: { slug: string }) {
  const snippet = JSON.stringify(
    { mcpServers: { contextbridge: { command: 'contextbridge-mcp', args: ['--project', slug] } } },
    null,
    2,
  )
  return (
    <pre className="overflow-x-auto rounded-md border bg-muted/40 p-3 text-xs">
      <code>{snippet}</code>
    </pre>
  )
}

function ProjectMcpSetup({ projectId }: { projectId: string }) {
  const project = useProject(projectId)
  const setAutoApply = useSetMcpAutoApply(projectId)
  const createToken = useCreateToken()
  const [permission, setPermission] = useState<TokenPermission>('propose')
  const [lastToken, setLastToken] = useState<string | null>(null)

  if (project.isPending) return <LoadingState rows={3} />
  if (project.isError) return <ErrorState error={project.error} title="Couldn't load this project" />

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Claude Code</CardTitle>
          <CardDescription>
            Run <code className="font-mono">cb mcp install --project {project.data.slug}</code>, or add this to{' '}
            <code className="font-mono">.mcp.json</code> yourself:
          </CardDescription>
        </CardHeader>
        <CardContent>
          <ConfigSnippet slug={project.data.slug} />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Auto-apply</CardTitle>
          <CardDescription>
            Let a clean, AUTO-classified MCP write land without a human reviewing it first (PLAN §15.4). Off by
            default.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <label className="flex items-center gap-2 text-sm">
            <Checkbox
              checked={project.data.mcp_auto_apply}
              disabled={setAutoApply.isPending}
              onCheckedChange={(value) => {
                setAutoApply.mutate(value === true, {
                  onError: (error) => {
                    toast.error(error instanceof Error ? error.message : 'Could not change this setting.')
                  },
                })
              }}
            />
            Auto-apply clean changes from MCP
          </label>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">MCP token</CardTitle>
          <CardDescription>Only needed for a client other than Claude Code, which mints its own.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="flex flex-wrap items-end gap-3">
            <div className="space-y-2">
              <Label>Permission</Label>
              <Select value={permission} onValueChange={(value) => { setPermission(value as TokenPermission) }}>
                <SelectTrigger className="w-36 capitalize"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="read">read</SelectItem>
                  <SelectItem value="propose">propose</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <Button
              disabled={createToken.isPending}
              onClick={() => {
                createToken.mutate(
                  {
                    name: `MCP: ${project.data.name}`,
                    client_kind: 'mcp',
                    scope_project_id: projectId,
                    permission,
                  },
                  {
                    onSuccess: (created) => {
                      setLastToken(created.token)
                    },
                    onError: (error) => {
                      toast.error(error instanceof Error ? error.message : 'Could not create a token.')
                    },
                  },
                )
              }}
            >
              {createToken.isPending ? 'Creating…' : 'Create MCP token'}
            </Button>
          </div>
          {lastToken ? (
            <Alert>
              <AlertDescription className="space-y-1">
                <p className="font-mono text-xs break-all">{lastToken}</p>
                <p>This is shown once. Store it in your client's config now.</p>
              </AlertDescription>
            </Alert>
          ) : null}
        </CardContent>
      </Card>
    </div>
  )
}

export default function Mcp() {
  const projects = useProjects()
  const [projectId, setProjectId] = useState<string | undefined>(undefined)
  const tokens = useTokens()
  const revoke = useRevokeToken()
  const [revokingId, setRevokingId] = useState<string | undefined>(undefined)

  const effectiveProjectId = projectId ?? projects.data?.[0]?.id

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">MCP</h1>
        <p className="text-sm text-muted-foreground">
          Let an MCP-compatible agent read and propose changes to a project's context (PLAN §15). Verified
          clients: {VERIFIED_CLIENTS.join(', ')}. Any other client can use the config snippet below by hand.
        </p>
      </div>

      {projects.isPending ? <LoadingState rows={2} /> : null}
      {projects.isError ? <ErrorState error={projects.error} title="Couldn't load your projects" /> : null}

      {projects.data && projects.data.length > 0 ? (
        <div className="space-y-2">
          <Label>Project</Label>
          <Select value={effectiveProjectId} onValueChange={setProjectId}>
            <SelectTrigger className="w-64"><SelectValue /></SelectTrigger>
            <SelectContent>
              {projects.data.map((project) => (
                <SelectItem key={project.id} value={project.id}>
                  {project.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      ) : null}

      {effectiveProjectId ? <ProjectMcpSetup projectId={effectiveProjectId} /> : null}

      <Card>
        <CardHeader>
          <CardTitle className="text-base">MCP tokens</CardTitle>
        </CardHeader>
        <CardContent>
          {tokens.isPending ? <LoadingState rows={2} /> : null}
          {tokens.isError ? <ErrorState error={tokens.error} title="Couldn't load tokens" /> : null}
          {tokens.data ? (
            <TokenTable
              tokens={tokens.data.filter((token) => token.client_kind === 'mcp')}
              revokingId={revokingId}
              onRevoke={(tokenId) => {
                setRevokingId(tokenId)
                revoke.mutate(tokenId, {
                  onSettled: () => {
                    setRevokingId(undefined)
                  },
                  onError: (error) => {
                    toast.error(error instanceof Error ? error.message : 'Could not revoke this token.')
                  },
                })
              }}
            />
          ) : null}
        </CardContent>
      </Card>
    </div>
  )
}
