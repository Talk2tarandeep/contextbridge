/**
 * `WS /ws` client (PLAN §19 Phase 17): one shared connection for the whole app, reconnecting with
 * exponential backoff. Project pages subscribe/unsubscribe as they mount/unmount (`useRealtime` in
 * `hooks.ts`); nothing here knows about TanStack Query — this module is transport only.
 */
import { apiBaseUrl } from './client'

export interface RealtimeMessage {
  type: string
  project_id?: string
  message?: string
  data?: Record<string, unknown>
}

type MessageListener = (message: RealtimeMessage) => void
type StatusListener = (connected: boolean) => void

const BASE_BACKOFF_MS = 1000
const MAX_BACKOFF_MS = 30_000

function wsUrl(): string {
  // apiBaseUrl() is e.g. "http://127.0.0.1:8787/api/v1" — same origin the REST client uses, just
  // ws(s):// instead of http(s):// so the session cookie rides along on the handshake the same
  // way it does on every fetch() call (credentials: 'include' has no WebSocket equivalent; the
  // browser attaches cookies to a same-origin WS handshake automatically instead).
  return apiBaseUrl().replace(/^http/, 'ws') + '/ws'
}

export class RealtimeConnection {
  private socket: WebSocket | null = null
  private attempt = 0
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null
  private readonly subscriptions = new Set<string>()
  private readonly messageListeners = new Set<MessageListener>()
  private readonly statusListeners = new Set<StatusListener>()
  private connected = false
  private everStarted = false

  /** Idempotent: safe to call from every mounting component. Only the first call actually opens a
   * socket; later ones no-op (a closed connection reconnects on its own via backoff). */
  ensureStarted(): void {
    if (this.everStarted) return
    this.everStarted = true
    this.open()
  }

  private open(): void {
    let socket: WebSocket
    try {
      socket = new WebSocket(wsUrl())
    } catch {
      this.scheduleReconnect()
      return
    }
    this.socket = socket

    socket.onopen = () => {
      this.attempt = 0
      this.setConnected(true)
      for (const projectId of this.subscriptions) {
        socket.send(JSON.stringify({ action: 'subscribe', project_id: projectId }))
      }
    }
    socket.onmessage = (event) => {
      let parsed: RealtimeMessage
      try {
        parsed = JSON.parse(event.data as string) as RealtimeMessage
      } catch {
        return
      }
      for (const listener of this.messageListeners) listener(parsed)
    }
    socket.onclose = () => {
      this.socket = null
      this.setConnected(false)
      this.scheduleReconnect()
    }
    socket.onerror = () => {
      socket.close()
    }
  }

  private scheduleReconnect(): void {
    if (this.reconnectTimer !== null) return
    const delay = Math.min(BASE_BACKOFF_MS * 2 ** this.attempt, MAX_BACKOFF_MS)
    this.attempt += 1
    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null
      this.open()
    }, delay)
  }

  subscribe(projectId: string): void {
    this.ensureStarted()
    this.subscriptions.add(projectId)
    if (this.socket?.readyState === WebSocket.OPEN) {
      this.socket.send(JSON.stringify({ action: 'subscribe', project_id: projectId }))
    }
  }

  unsubscribe(projectId: string): void {
    this.subscriptions.delete(projectId)
    if (this.socket?.readyState === WebSocket.OPEN) {
      this.socket.send(JSON.stringify({ action: 'unsubscribe', project_id: projectId }))
    }
  }

  onMessage(listener: MessageListener): () => void {
    this.messageListeners.add(listener)
    return () => {
      this.messageListeners.delete(listener)
    }
  }

  onStatusChange(listener: StatusListener): () => void {
    this.statusListeners.add(listener)
    listener(this.connected)
    return () => {
      this.statusListeners.delete(listener)
    }
  }

  isConnected(): boolean {
    return this.connected
  }

  /** Signed out: stop reconnecting until something subscribes again. */
  reset(): void {
    this.subscriptions.clear()
    if (this.reconnectTimer !== null) {
      clearTimeout(this.reconnectTimer)
      this.reconnectTimer = null
    }
    this.attempt = 0
    this.everStarted = false
    if (this.socket !== null) {
      // Detach first: the real close() this triggers would otherwise run onclose, which
      // schedules a reconnect — exactly what reset() exists to prevent.
      this.socket.onclose = null
      this.socket.onerror = null
      this.socket.close()
      this.socket = null
    }
    this.setConnected(false)
  }

  private setConnected(value: boolean): void {
    if (this.connected === value) return
    this.connected = value
    for (const listener of this.statusListeners) listener(value)
  }
}

export const realtime = new RealtimeConnection()
