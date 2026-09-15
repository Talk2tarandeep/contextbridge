/**
 * TanStack Query hooks, one per API operation the UI needs. Request/response shapes come from the
 * generated `components['schemas']` types (`api/schema.d.ts`); `useCommitOps` is the one mutation
 * that drives every context edit (add/update/archive/status/document), so pages don't need a
 * separate hook per entity shortcut.
 */
import { useMutation, useQuery, useQueryClient, type UseQueryResult } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { api, apiBaseUrl } from './client'
import type { components } from './schema'
import { realtime, type RealtimeMessage } from './ws'

type Schemas = components['schemas']
export type ProjectSummary = Schemas['ProjectSummary']
export type ProjectContext = Schemas['ProjectContext']
export type ContextOp = Schemas['CommitOpsRequest']['ops'][number]
export type CommitResult = Schemas['CommitResult']
export type VersionMeta = Schemas['VersionMeta']
export type ContextSnapshot = Schemas['ContextSnapshot']
export type ContextDiff = Schemas['ContextDiff']
export type ChangesSince = Schemas['ChangesSince']
export type SessionSummary = Schemas['SessionSummary']
export type ImportStartResult = Schemas['ImportStartResult']
export type ImportView = Schemas['ImportView']
export type JobView = Schemas['JobView']
export type ProposalView = Schemas['ProposalView']
export type ProposedChange = Schemas['ProposedChange']
export type ApplyResult = Schemas['ApplyResult']
export type HandoffDetail = Schemas['HandoffDetail']
export type HandoffSummary = Schemas['HandoffSummary']
export type ValidationResult = Schemas['ValidationResult']
export type ValidationCheck = Schemas['ValidationCheck']
export type UserInfo = Schemas['UserInfo']
export type HandoffTarget = Schemas['HandoffCreateRequest']['target']
export type ImportProvider = Schemas['ImportCreateRequest']['provider']
export type Task = Schemas['Task']
export type Decision = Schemas['Decision']
export type Bug = Schemas['Bug']
export type FailedAttempt = Schemas['FailedAttempt']
export type TechStackItem = Schemas['TechStackItem']
export type ImportantFile = Schemas['ImportantFile']
export type Requirement = Schemas['Requirement']
export type Constraint = Schemas['Constraint']
export type StateNote = Schemas['StateNote']
export type NextAction = Schemas['NextAction']
export type Preference = Schemas['Preference']
export type ConflictView = Schemas['ConflictView']
export type GitStateSummary = Schemas['GitStateSummary']
export type QualityReport = Schemas['QualityReport']
export type QualityDimension = Schemas['QualityDimension']
export type TokenSummary = Schemas['TokenSummary']
export type TokenCreated = Schemas['TokenCreated']
export type TokenPermission = Schemas['TokenCreateRequest']['permission']
export type TokenClientKind = Schemas['TokenCreateRequest']['client_kind']
export type AuditEntry = Schemas['AuditEntry']

// ------------------------------------------------------------------ auth

export function useMe() {
  return useQuery({
    queryKey: ['auth', 'me'],
    queryFn: () => api.get<UserInfo>('/auth/me'),
    retry: false,
  })
}

export function useLoginWithPassword() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: { email: string; password: string }) => api.post<UserInfo>('/auth/login', body),
    onSuccess: (user) => {
      queryClient.setQueryData(['auth', 'me'], user)
    },
  })
}

export function useRegister() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: { email: string; password: string; displayName: string }) =>
      api.post<UserInfo>('/auth/register', {
        email: body.email,
        password: body.password,
        display_name: body.displayName,
      }),
    onSuccess: (user) => {
      queryClient.setQueryData(['auth', 'me'], user)
    },
  })
}

export function useLogout() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => api.post<void>('/auth/logout'),
    onSuccess: () => {
      queryClient.setQueryData(['auth', 'me'], null)
      queryClient.clear()
      realtime.reset()
    },
  })
}

// ------------------------------------------------------------------ projects

export function useProjects() {
  return useQuery({ queryKey: ['projects'], queryFn: () => api.get<ProjectSummary[]>('/projects') })
}

export function useProject(projectId: string | undefined) {
  return useQuery({
    queryKey: ['project', projectId],
    queryFn: () => api.get<ProjectSummary>(`/projects/${projectId}`),
    enabled: projectId !== undefined,
  })
}

export function useCreateProject() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['ProjectCreateRequest']) => api.post<ProjectSummary>('/projects', body),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['projects'] })
    },
  })
}

export function useSetMcpAutoApply(projectId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (enabled: boolean) =>
      api.patch<ProjectSummary>(`/projects/${projectId}/mcp-auto-apply`, { enabled }),
    onSuccess: (project) => {
      queryClient.setQueryData(['project', projectId], project)
      void queryClient.invalidateQueries({ queryKey: ['projects'] })
    },
  })
}

export function useQuality(projectId: string | undefined) {
  return useQuery({
    queryKey: ['quality', projectId],
    queryFn: () => api.get<QualityReport>(`/projects/${projectId}/quality`),
    enabled: projectId !== undefined,
  })
}

export function useDeleteProject() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (projectId: string) => api.delete<void>(`/projects/${projectId}`),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['projects'] })
    },
  })
}

export function useAuditLog(projectId: string | undefined) {
  return useQuery({
    queryKey: ['audit', projectId],
    queryFn: () => api.get<AuditEntry[]>(`/projects/${projectId}/audit`),
    enabled: projectId !== undefined,
  })
}

// ------------------------------------------------------------------ context

export function useProjectContext(projectId: string | undefined) {
  return useQuery({
    queryKey: ['context', projectId],
    queryFn: () => api.get<ProjectContext>(`/projects/${projectId}/context`),
    enabled: projectId !== undefined,
  })
}

function invalidateAfterCommit(queryClient: ReturnType<typeof useQueryClient>, projectId: string) {
  void queryClient.invalidateQueries({ queryKey: ['context', projectId] })
  void queryClient.invalidateQueries({ queryKey: ['versions', projectId] })
  void queryClient.invalidateQueries({ queryKey: ['project', projectId] })
}

export function useCommitOps(projectId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: { baseVersion: number; ops: ContextOp[]; message?: string }) =>
      api.post<CommitResult>(`/projects/${projectId}/context/ops`, {
        base_version: body.baseVersion,
        ops: body.ops,
        message: body.message,
      }),
    onSuccess: () => {
      invalidateAfterCommit(queryClient, projectId)
    },
  })
}

// ------------------------------------------------------------------ versions, diff, restore

export function useVersions(projectId: string | undefined) {
  return useQuery({
    queryKey: ['versions', projectId],
    queryFn: () => api.get<VersionMeta[]>(`/projects/${projectId}/versions`),
    enabled: projectId !== undefined,
  })
}

export function useVersion(projectId: string | undefined, number: number | undefined) {
  return useQuery({
    queryKey: ['version', projectId, number],
    queryFn: () => api.get<ContextSnapshot>(`/projects/${projectId}/versions/${String(number)}`),
    enabled: projectId !== undefined && number !== undefined,
  })
}

export function useDiff(projectId: string | undefined, from: number | undefined, to: number | undefined) {
  return useQuery({
    queryKey: ['diff', projectId, from, to],
    queryFn: () => api.get<ContextDiff>(`/projects/${projectId}/diff`, { from, to }),
    enabled: projectId !== undefined && from !== undefined && to !== undefined,
  })
}

export function useChangesSince(projectId: string | undefined, since: number | undefined) {
  return useQuery({
    queryKey: ['changes', projectId, since],
    queryFn: () => api.get<ChangesSince>(`/projects/${projectId}/changes`, { since }),
    enabled: projectId !== undefined && since !== undefined,
  })
}

export function useRestore(projectId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (versionNumber: number) =>
      api.post<CommitResult>(`/projects/${projectId}/versions/${String(versionNumber)}/restore`),
    onSuccess: () => {
      invalidateAfterCommit(queryClient, projectId)
    },
  })
}

// ------------------------------------------------------------------ sessions

export function useSessions(projectId: string | undefined) {
  return useQuery({
    queryKey: ['sessions', projectId],
    queryFn: () => api.get<SessionSummary[]>(`/projects/${projectId}/sessions`),
    enabled: projectId !== undefined,
  })
}

// ------------------------------------------------------------------ imports and proposals

export function useStartImport(projectId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: {
      rawText: string
      provider?: ImportProvider
      consent?: boolean
      conversationEndedAt?: string
    }) =>
      api.post<ImportStartResult>(`/projects/${projectId}/imports`, {
        raw_text: body.rawText,
        provider: body.provider,
        consent: body.consent,
        conversation_ended_at: body.conversationEndedAt,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['context', projectId] })
      void queryClient.invalidateQueries({ queryKey: ['imports', projectId] })
    },
  })
}

export function useImport(projectId: string | undefined, importId: string | undefined) {
  return useQuery({
    queryKey: ['import', projectId, importId],
    queryFn: () => api.get<ImportView>(`/projects/${projectId}/imports/${importId}`),
    enabled: projectId !== undefined && importId !== undefined,
  })
}

export function useImports(projectId: string | undefined) {
  return useQuery({
    queryKey: ['imports', projectId],
    queryFn: () => api.get<ImportView[]>(`/projects/${projectId}/imports`),
    enabled: projectId !== undefined,
  })
}

const ACTIVE_JOB_STATUSES = new Set(['queued', 'running'])

export function useJob(jobId: string | undefined) {
  return useQuery({
    queryKey: ['job', jobId],
    queryFn: () => api.get<JobView>(`/jobs/${jobId}`),
    enabled: jobId !== undefined,
    refetchInterval: (query) => (ACTIVE_JOB_STATUSES.has(query.state.data?.status ?? '') ? 800 : false),
  })
}

export function useProposal(projectId: string | undefined, proposalId: string | undefined) {
  return useQuery({
    queryKey: ['proposal', projectId, proposalId],
    queryFn: () => api.get<ProposalView>(`/projects/${projectId}/proposals/${proposalId}`),
    enabled: projectId !== undefined && proposalId !== undefined,
  })
}

export function useApplyProposal(projectId: string, proposalId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: { selectedChangeIds: string[]; releasedQuarantineIds?: string[] }) =>
      api.post<ApplyResult>(`/projects/${projectId}/proposals/${proposalId}/apply`, {
        selected_change_ids: body.selectedChangeIds,
        released_quarantine_ids: body.releasedQuarantineIds ?? [],
      }),
    onSuccess: () => {
      invalidateAfterCommit(queryClient, projectId)
      void queryClient.invalidateQueries({ queryKey: ['proposal', projectId, proposalId] })
      void queryClient.invalidateQueries({ queryKey: ['imports', projectId] })
    },
  })
}

export function useRejectProposal(projectId: string, proposalId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (note?: string) =>
      api.post<void>(`/projects/${projectId}/proposals/${proposalId}/reject`, { note }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['proposal', projectId, proposalId] })
      void queryClient.invalidateQueries({ queryKey: ['imports', projectId] })
    },
  })
}

// ------------------------------------------------------------------ handoffs and export

export function useValidateHandoff(projectId: string) {
  return useMutation({
    mutationFn: (body: { target: HandoffTarget; budgetTokens?: number }) =>
      api.post<ValidationResult>(`/projects/${projectId}/handoffs/validate`, {
        target: body.target,
        budget_tokens: body.budgetTokens,
      }),
  })
}

export function useCreateHandoff(projectId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: { target: HandoffTarget; budgetTokens?: number; overrideWarnings?: boolean }) =>
      api.post<HandoffDetail>(`/projects/${projectId}/handoffs`, {
        target: body.target,
        budget_tokens: body.budgetTokens,
        override_warnings: body.overrideWarnings ?? false,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['handoffs', projectId] })
    },
  })
}

export function useHandoffs(projectId: string | undefined) {
  return useQuery({
    queryKey: ['handoffs', projectId],
    queryFn: () => api.get<HandoffSummary[]>(`/projects/${projectId}/handoffs`),
    enabled: projectId !== undefined,
  })
}

export function useHandoff(projectId: string | undefined, handoffId: string | undefined) {
  return useQuery({
    queryKey: ['handoff', projectId, handoffId],
    queryFn: () => api.get<HandoffDetail>(`/projects/${projectId}/handoffs/${handoffId}`),
    enabled: projectId !== undefined && handoffId !== undefined,
  })
}

/** An absolute URL, for a plain `<a href download>` link: the browser navigates there directly
 * (same-site as the API, so the session cookie is sent) and the server's own
 * `Content-Disposition: attachment` header drives the download — no JS fetch needed. */
export function downloadHandoffUrl(projectId: string, handoffId: string, format: 'json' | 'markdown'): string {
  return `${apiBaseUrl()}/projects/${projectId}/handoffs/${handoffId}/download?format=${format}`
}

export function useExportProject(projectId: string | undefined) {
  return useQuery({
    queryKey: ['export', projectId],
    queryFn: () => api.get<Schemas['ContextPackage']>(`/projects/${projectId}/export`),
    enabled: false,
  })
}

/** "Publish for MCP" (PLAN §12.1): marks one handoff as the project's `published_handoff_id`, the
 * one served at the MCP resource `contextbridge://project/handoff/latest`. */
export function usePublishHandoff(projectId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (handoffId: string) =>
      api.post<ProjectSummary>(`/projects/${projectId}/handoffs/${handoffId}/publish`),
    onSuccess: (project) => {
      queryClient.setQueryData(['project', projectId], project)
      void queryClient.invalidateQueries({ queryKey: ['projects'] })
    },
  })
}

export function useUnpublishHandoff(projectId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => api.delete<ProjectSummary>(`/projects/${projectId}/handoffs/publish`),
    onSuccess: (project) => {
      queryClient.setQueryData(['project', projectId], project)
      void queryClient.invalidateQueries({ queryKey: ['projects'] })
    },
  })
}

// ------------------------------------------------------------------ conflicts

export function useConflicts(projectId: string | undefined, status?: string) {
  return useQuery({
    queryKey: ['conflicts', projectId, status],
    queryFn: () => api.get<ConflictView[]>(`/projects/${projectId}/conflicts`, { status }),
    enabled: projectId !== undefined,
  })
}

export function useResolveConflict(projectId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ conflictId, ...body }: { conflictId: string } & Schemas['ResolveConflictRequest']) =>
      api.post<ConflictView>(`/projects/${projectId}/conflicts/${conflictId}/resolve`, body),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['conflicts', projectId] })
      invalidateAfterCommit(queryClient, projectId)
    },
  })
}

// ------------------------------------------------------------------ git

export function useGitState(projectId: string | undefined) {
  return useQuery({
    queryKey: ['git', projectId],
    queryFn: () => api.get<GitStateSummary | null>(`/projects/${projectId}/git`),
    enabled: projectId !== undefined,
  })
}

export function useGitSync(projectId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => api.post<GitStateSummary>(`/projects/${projectId}/git/sync`),
    onSuccess: (state) => {
      queryClient.setQueryData(['git', projectId], state)
      void queryClient.invalidateQueries({ queryKey: ['context', projectId] })
    },
  })
}

// ------------------------------------------------------------------ API tokens

export function useTokens() {
  return useQuery({ queryKey: ['tokens'], queryFn: () => api.get<TokenSummary[]>('/auth/tokens') })
}

export function useCreateToken() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['TokenCreateRequest']) => api.post<TokenCreated>('/auth/tokens', body),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['tokens'] })
    },
  })
}

export function useRevokeToken() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (tokenId: string) => api.delete<void>(`/auth/tokens/${tokenId}`),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['tokens'] })
    },
  })
}

// ------------------------------------------------------------------ realtime (WebSockets, PLAN
// §19 Phase 17)

const REALTIME_EVENTS = new Set(['context.version_created', 'git.synced', 'conflict.created'])
/** No WebSocket push for this long: assume the connection is stuck reconnecting and fall back to
 * a slow poll, so a tab left open through a network blip still catches up eventually. */
const FALLBACK_POLL_MS = 15_000

/** Mounted once per project (in `ProjectShell`), not per page: subscribes to that project's
 * channel for as long as any of its pages are open, and keeps every page's cache current without
 * each one needing its own WebSocket logic. `context.version_created`/`git.synced`/
 * `conflict.created` all just invalidate `['context', projectId]` — that one query's `live`
 * already carries Git state and open conflicts, so one invalidation covers all three.
 * `job.progress`/`job.done` update `['job', jobId]` directly instead: those are useless to
 * `['context', projectId]`, and `useJob`'s own polling is a fine fallback for them already. */
export function useRealtime(projectId: string | undefined): { connected: boolean } {
  const queryClient = useQueryClient()
  const [connected, setConnected] = useState(realtime.isConnected())

  useEffect(() => realtime.onStatusChange(setConnected), [])

  useEffect(() => {
    if (projectId === undefined) return
    realtime.subscribe(projectId)
    return () => {
      realtime.unsubscribe(projectId)
    }
  }, [projectId])

  useEffect(() => {
    if (projectId === undefined) return
    return realtime.onMessage((message: RealtimeMessage) => {
      if (message.project_id !== projectId) return
      if (REALTIME_EVENTS.has(message.type)) {
        void queryClient.invalidateQueries({ queryKey: ['context', projectId] })
        void queryClient.invalidateQueries({ queryKey: ['versions', projectId] })
        return
      }
      if (message.type === 'job.progress' || message.type === 'job.done') {
        const data = message.data as
          | {
              job_id: string
              status: JobView['status']
              stage: string | null
              progress: number | null
            }
          | undefined
        if (!data) return
        queryClient.setQueryData<JobView>(['job', data.job_id], (prev) =>
          prev
            ? { ...prev, status: data.status, stage: data.stage, progress: data.progress ?? prev.progress }
            : prev,
        )
      }
    })
  }, [projectId, queryClient])

  useEffect(() => {
    if (projectId === undefined || connected) return
    const interval = setInterval(() => {
      void queryClient.invalidateQueries({ queryKey: ['context', projectId] })
    }, FALLBACK_POLL_MS)
    return () => {
      clearInterval(interval)
    }
  }, [projectId, connected, queryClient])

  return { connected }
}

export type { UseQueryResult }
