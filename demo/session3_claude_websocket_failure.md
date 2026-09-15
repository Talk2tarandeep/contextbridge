## Current state
- Alerts are stored in PostgreSQL, but the dashboard still polls for them every 5 seconds.

## Failed attempts
- Poll /alerts every 5 seconds from the dashboard — rejected: added up to 5 seconds of alert latency and hundreds of idle requests per hour per dashboard.
  recommendation: Do not repeat; push alerts over a WebSocket stream instead.
  related_decision_key: realtime.transport

## Decisions
- key: realtime.transport
  decision: Use WebSockets for live alerts
  value: WebSocket
  reason: Polling added up to 5 seconds of latency and constant idle traffic
  alternatives: HTTP polling, Server-sent events
- key: queue.broker
  decision: Use Redis pub/sub to fan out alert events
  value: Redis pub/sub
  reason: Lets several API workers publish to every connected dashboard

## Tasks
- [done] Prototype live alerts with polling
- [active] Implement WebSocket alerts
  description: Stream new fraud alerts to the dashboard over a WebSocket.
  related_files: backend/websocket.py, frontend/src/hooks/useAlerts.ts

## Tech stack
- Redis 7 (service)

## Important files
- backend/websocket.py: WebSocket alert stream
