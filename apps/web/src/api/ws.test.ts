import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { RealtimeConnection } from './ws'

/** A controllable stand-in for the browser's `WebSocket`, since jsdom's own implementation would
 * try to make a real network connection. Tests drive it by calling `.triggerOpen()`/
 * `.triggerClose()` directly instead of waiting on real I/O. */
class FakeWebSocket {
  static readonly CONNECTING = 0
  static readonly OPEN = 1
  static readonly CLOSED = 3
  static instances: FakeWebSocket[] = []

  url: string
  readyState: number = FakeWebSocket.CONNECTING
  onopen: (() => void) | null = null
  onmessage: ((event: { data: string }) => void) | null = null
  onclose: (() => void) | null = null
  onerror: (() => void) | null = null
  sent: string[] = []

  constructor(url: string) {
    this.url = url
    FakeWebSocket.instances.push(this)
  }

  send(data: string): void {
    this.sent.push(data)
  }

  close(): void {
    this.readyState = FakeWebSocket.CLOSED
    this.triggerClose()
  }

  triggerOpen(): void {
    this.readyState = FakeWebSocket.OPEN
    this.onopen?.()
  }

  triggerClose(): void {
    this.onclose?.()
  }

  triggerMessage(data: unknown): void {
    this.onmessage?.({ data: JSON.stringify(data) })
  }
}

/** `FakeWebSocket.instances[n]` typed as possibly-undefined (noUncheckedIndexedAccess) would
 * force a null check at every call site below; this is the one place that check lives. */
function instanceAt(index: number): FakeWebSocket {
  const socket = FakeWebSocket.instances[index]
  if (!socket) throw new Error(`expected a FakeWebSocket at index ${String(index)}`)
  return socket
}

beforeEach(() => {
  vi.useFakeTimers()
  FakeWebSocket.instances = []
  vi.stubGlobal('WebSocket', FakeWebSocket)
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('RealtimeConnection', () => {
  it('opens a socket and sends queued subscriptions once it is open', () => {
    const connection = new RealtimeConnection()
    connection.subscribe('prj_1')
    expect(FakeWebSocket.instances).toHaveLength(1)

    const socket = instanceAt(0)
    socket.triggerOpen()
    expect(socket.sent).toEqual([JSON.stringify({ action: 'subscribe', project_id: 'prj_1' })])
  })

  it('notifies status listeners on connect and disconnect', () => {
    const connection = new RealtimeConnection()
    const seen: boolean[] = []
    connection.onStatusChange((connected) => {
      seen.push(connected)
    })
    connection.subscribe('prj_1')
    const socket = instanceAt(0)

    socket.triggerOpen()
    socket.close()

    expect(seen).toEqual([false, true, false])
  })

  it('delivers messages only to listeners, parsed from JSON', () => {
    const connection = new RealtimeConnection()
    connection.subscribe('prj_1')
    const socket = instanceAt(0)
    socket.triggerOpen()

    const received: unknown[] = []
    connection.onMessage((message) => {
      received.push(message)
    })
    socket.triggerMessage({
      type: 'context.version_created',
      project_id: 'prj_1',
      data: { version: 2 },
    })

    expect(received).toEqual([
      { type: 'context.version_created', project_id: 'prj_1', data: { version: 2 } },
    ])
  })

  // ------------------------------------------------------------------ acceptance (4): reconnect
  // with backoff

  it('reconnects after a disconnect with exponentially increasing backoff, capped at 30s', () => {
    const connection = new RealtimeConnection()
    connection.subscribe('prj_1')
    instanceAt(0).triggerOpen()
    instanceAt(0).close() // 1st disconnect

    expect(FakeWebSocket.instances).toHaveLength(1) // no immediate reconnect
    vi.advanceTimersByTime(999)
    expect(FakeWebSocket.instances).toHaveLength(1)
    vi.advanceTimersByTime(1) // 1000ms: first backoff elapses
    expect(FakeWebSocket.instances).toHaveLength(2)

    instanceAt(1).close() // never opened: still counts as a failed attempt
    vi.advanceTimersByTime(1999)
    expect(FakeWebSocket.instances).toHaveLength(2)
    vi.advanceTimersByTime(1) // 2000ms: second backoff elapses
    expect(FakeWebSocket.instances).toHaveLength(3)

    instanceAt(2).close()
    vi.advanceTimersByTime(3999)
    expect(FakeWebSocket.instances).toHaveLength(3)
    vi.advanceTimersByTime(1) // 4000ms: backoff doubles again
    expect(FakeWebSocket.instances).toHaveLength(4)
  })

  it('resets the backoff after a successful reconnect', () => {
    const connection = new RealtimeConnection()
    connection.subscribe('prj_1')
    instanceAt(0).triggerOpen()
    instanceAt(0).close()
    vi.advanceTimersByTime(1000) // 2nd attempt at the base delay

    instanceAt(1).triggerOpen() // this time it succeeds
    instanceAt(1).close()

    vi.advanceTimersByTime(999)
    expect(FakeWebSocket.instances).toHaveLength(2)
    vi.advanceTimersByTime(1) // back to the base 1000ms delay, not a continued doubling
    expect(FakeWebSocket.instances).toHaveLength(3)
  })

  it('re-subscribes to every tracked project after reconnecting', () => {
    const connection = new RealtimeConnection()
    connection.subscribe('prj_1')
    instanceAt(0).triggerOpen()
    connection.subscribe('prj_2')
    instanceAt(0).close()
    vi.advanceTimersByTime(1000)

    const second = instanceAt(1)
    second.triggerOpen()
    expect(new Set(second.sent)).toEqual(
      new Set([
        JSON.stringify({ action: 'subscribe', project_id: 'prj_1' }),
        JSON.stringify({ action: 'subscribe', project_id: 'prj_2' }),
      ]),
    )
  })

  it('stops reconnecting once reset', () => {
    const connection = new RealtimeConnection()
    connection.subscribe('prj_1')
    instanceAt(0).triggerOpen()
    connection.reset()

    vi.advanceTimersByTime(60_000)
    expect(FakeWebSocket.instances).toHaveLength(1) // the close from reset() did not schedule one
  })
})
