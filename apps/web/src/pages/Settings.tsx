import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { toast } from 'sonner'
import { useCreateToken, useLogout, useMe, useRevokeToken, useTokens, type TokenClientKind, type TokenPermission } from '@/api/hooks'
import { ErrorState } from '@/components/ErrorState'
import { LoadingState } from '@/components/LoadingState'
import { TokenTable } from '@/components/tokens/TokenTable'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'

function TokensCard() {
  const tokens = useTokens()
  const createToken = useCreateToken()
  const revoke = useRevokeToken()
  const [name, setName] = useState('')
  const [clientKind, setClientKind] = useState<TokenClientKind>('other')
  const [permission, setPermission] = useState<TokenPermission>('read')
  const [lastToken, setLastToken] = useState<string | null>(null)
  const [revokingId, setRevokingId] = useState<string | undefined>(undefined)

  return (
    <Card>
      <CardHeader>
        <CardTitle>API tokens</CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        <form
          className="flex flex-wrap items-end gap-3"
          onSubmit={(event) => {
            event.preventDefault()
            if (!name.trim()) return
            createToken.mutate(
              { name, client_kind: clientKind, permission },
              {
                onSuccess: (created) => {
                  setLastToken(created.token)
                  setName('')
                },
                onError: (error) => {
                  toast.error(error instanceof Error ? error.message : 'Could not create a token.')
                },
              },
            )
          }}
        >
          <div className="space-y-2">
            <Label htmlFor="token-name">Name</Label>
            <Input
              id="token-name"
              required
              className="w-48"
              value={name}
              onChange={(event) => {
                setName(event.target.value)
              }}
            />
          </div>
          <div className="space-y-2">
            <Label>Kind</Label>
            <Select value={clientKind} onValueChange={(value) => { setClientKind(value as TokenClientKind) }}>
              <SelectTrigger className="w-32 capitalize"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="cli">cli</SelectItem>
                <SelectItem value="other">other</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-2">
            <Label>Permission</Label>
            <Select value={permission} onValueChange={(value) => { setPermission(value as TokenPermission) }}>
              <SelectTrigger className="w-32 capitalize"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="read">read</SelectItem>
                <SelectItem value="propose">propose</SelectItem>
                <SelectItem value="write">write</SelectItem>
                <SelectItem value="admin">admin</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <Button type="submit" disabled={createToken.isPending || !name.trim()}>
            {createToken.isPending ? 'Creating…' : 'Create token'}
          </Button>
        </form>

        {lastToken ? (
          <Alert>
            <AlertDescription className="space-y-1">
              <p className="font-mono text-xs break-all">{lastToken}</p>
              <p>This is shown once. Store it now.</p>
            </AlertDescription>
          </Alert>
        ) : null}

        {tokens.isPending ? <LoadingState rows={2} /> : null}
        {tokens.isError ? <ErrorState error={tokens.error} title="Couldn't load tokens" /> : null}
        {tokens.data ? (
          <TokenTable
            tokens={tokens.data}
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
  )
}

export default function Settings() {
  const me = useMe()
  const logout = useLogout()
  const navigate = useNavigate()

  if (me.isPending) return <LoadingState rows={2} />
  if (me.isError) return <ErrorState error={me.error} title="Couldn't load your profile" />

  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <h1 className="text-2xl font-semibold tracking-tight">Settings</h1>
      <Card>
        <CardHeader>
          <CardTitle>Profile</CardTitle>
        </CardHeader>
        <CardContent className="space-y-1 text-sm">
          <p>{me.data.email}</p>
          <p className="text-muted-foreground">{me.data.display_name}</p>
        </CardContent>
      </Card>
      <TokensCard />
      <Button
        variant="outline"
        disabled={logout.isPending}
        onClick={() => {
          logout.mutate(undefined, {
            onSuccess: () => {
              navigate('/login')
            },
          })
        }}
      >
        {logout.isPending ? 'Signing out…' : 'Sign out'}
      </Button>
    </div>
  )
}
