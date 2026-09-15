import { useState } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { useLoginWithPassword, useMe, useRegister } from '@/api/hooks'
import { ErrorState } from '@/components/ErrorState'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'

/** Password sign-in and cloud registration (PLAN §18.3, §19 Phase 16) share this one form: local
 * mode's usual path is the `make login-link` flow described below, but a password account works
 * in either mode (the backend accepts it in both; only *refresh-token* issuance is cloud-only),
 * so registration is not hidden behind a mode check the frontend has no reliable way to know. */
export default function Login() {
  const me = useMe()
  const location = useLocation()
  const login = useLoginWithPassword()
  const register = useRegister()
  const [mode, setMode] = useState<'sign-in' | 'register'>('sign-in')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [displayName, setDisplayName] = useState('')

  if (me.data) {
    const from = (location.state as { from?: { pathname: string } } | null)?.from
    return <Navigate to={from?.pathname ?? '/app/projects'} replace />
  }

  const pending = mode === 'sign-in' ? login.isPending : register.isPending
  const error = mode === 'sign-in' ? login.error : register.error
  const isError = mode === 'sign-in' ? login.isError : register.isError

  return (
    <main className="mx-auto flex min-h-svh max-w-md flex-col justify-center gap-6 px-6">
      <div className="space-y-1 text-center">
        <img
          src="/brand/contextbridge-mark.png"
          alt=""
          aria-hidden="true"
          className="mx-auto h-10 w-auto"
        />
        <h1 className="text-2xl font-semibold tracking-tight">ContextBridge</h1>
        <p className="text-sm text-muted-foreground">Move your work, not your explanation.</p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>{mode === 'sign-in' ? 'Sign in' : 'Create an account'}</CardTitle>
          <CardDescription>
            {mode === 'sign-in' ? (
              <>
                First time on this machine? Run{' '}
                <code className="rounded bg-muted px-1 py-0.5">make login-link</code> in your terminal and open the
                printed link — it brings you back here signed in.
              </>
            ) : (
              'A password of at least 12 characters, for signing in from anywhere this API is reachable.'
            )}
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form
            className="space-y-4"
            onSubmit={(event) => {
              event.preventDefault()
              if (mode === 'sign-in') {
                login.mutate({ email, password })
              } else {
                register.mutate({ email, password, displayName })
              }
            }}
          >
            {mode === 'register' ? (
              <div className="space-y-2">
                <Label htmlFor="display-name">Name</Label>
                <Input
                  id="display-name"
                  autoComplete="name"
                  required
                  value={displayName}
                  onChange={(event) => {
                    setDisplayName(event.target.value)
                  }}
                />
              </div>
            ) : null}
            <div className="space-y-2">
              <Label htmlFor="email">Email</Label>
              <Input
                id="email"
                type="email"
                autoComplete="email"
                required
                value={email}
                onChange={(event) => {
                  setEmail(event.target.value)
                }}
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="password">Password</Label>
              <Input
                id="password"
                type="password"
                autoComplete={mode === 'sign-in' ? 'current-password' : 'new-password'}
                minLength={mode === 'register' ? 12 : undefined}
                required
                value={password}
                onChange={(event) => {
                  setPassword(event.target.value)
                }}
              />
            </div>
            {isError ? (
              <ErrorState error={error} title={mode === 'sign-in' ? "Couldn't sign you in" : "Couldn't create your account"} />
            ) : null}
            <Button type="submit" className="w-full" disabled={pending}>
              {pending ? 'Working…' : mode === 'sign-in' ? 'Sign in' : 'Create account'}
            </Button>
          </form>
          <button
            type="button"
            className="mt-4 w-full text-center text-xs text-muted-foreground underline-offset-4 hover:underline"
            onClick={() => {
              setMode(mode === 'sign-in' ? 'register' : 'sign-in')
              login.reset()
              register.reset()
            }}
          >
            {mode === 'sign-in' ? 'Create an account instead' : 'Sign in instead'}
          </button>
        </CardContent>
      </Card>
    </main>
  )
}
