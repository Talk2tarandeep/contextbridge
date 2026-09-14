import { useNavigate } from 'react-router-dom'
import { useLogout, useMe } from '@/api/hooks'
import { ErrorState } from '@/components/ErrorState'
import { LoadingState } from '@/components/LoadingState'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'

export default function Settings() {
  const me = useMe()
  const logout = useLogout()
  const navigate = useNavigate()

  if (me.isPending) return <LoadingState rows={2} />
  if (me.isError) return <ErrorState error={me.error} title="Couldn't load your profile" />

  return (
    <div className="mx-auto max-w-lg space-y-6">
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
