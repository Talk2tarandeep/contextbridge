import type { TokenSummary } from '@/api/hooks'
import { EmptyState } from '@/components/EmptyState'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'

/** Every API token: CLI, MCP, and everything else (PLAN §15.4, §17's "token management"). Revoking
 * is the only mutation here - creating one has its own form, since it needs to collect a name,
 * permission, and optional project scope before minting. */
export function TokenTable({
  tokens,
  onRevoke,
  revokingId,
}: {
  tokens: TokenSummary[]
  onRevoke: (tokenId: string) => void
  revokingId?: string
}) {
  if (tokens.length === 0) {
    return <EmptyState title="No tokens yet." description="Tokens let the CLI and MCP server act on your behalf." />
  }

  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Name</TableHead>
          <TableHead>Kind</TableHead>
          <TableHead>Permission</TableHead>
          <TableHead>Scope</TableHead>
          <TableHead>Last used</TableHead>
          <TableHead />
        </TableRow>
      </TableHeader>
      <TableBody>
        {tokens.map((token) => (
          <TableRow key={token.id}>
            <TableCell>
              {token.name} <span className="font-mono text-xs text-muted-foreground">{token.prefix}…</span>
            </TableCell>
            <TableCell className="capitalize">{token.client_kind}</TableCell>
            <TableCell className="capitalize">{token.permission}</TableCell>
            <TableCell className="font-mono text-xs">{token.scope_project_id ?? 'any project'}</TableCell>
            <TableCell className="text-xs text-muted-foreground">
              {token.last_used_at ? new Date(token.last_used_at).toLocaleDateString() : 'never'}
            </TableCell>
            <TableCell>
              {token.revoked_at ? (
                <Badge variant="secondary">revoked</Badge>
              ) : (
                <Button
                  size="sm"
                  variant="outline"
                  disabled={revokingId === token.id}
                  onClick={() => {
                    onRevoke(token.id)
                  }}
                >
                  {revokingId === token.id ? 'Revoking…' : 'Revoke'}
                </Button>
              )}
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}
