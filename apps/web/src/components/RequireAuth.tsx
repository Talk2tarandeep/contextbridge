import type { ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { useMe } from '@/api/hooks'
import { LoadingState } from '@/components/LoadingState'

/** Gate for everything under `/app`: shows a skeleton while the session is checked, sends
 * signed-out visitors to `/login`, and remembers where they were headed. */
export function RequireAuth({ children }: { children: ReactNode }) {
  const me = useMe()
  const location = useLocation()

  if (me.isPending) {
    return (
      <div className="mx-auto max-w-2xl p-8">
        <LoadingState rows={4} />
      </div>
    )
  }
  if (me.isError || !me.data) {
    return <Navigate to="/login" replace state={{ from: location }} />
  }
  return <>{children}</>
}
