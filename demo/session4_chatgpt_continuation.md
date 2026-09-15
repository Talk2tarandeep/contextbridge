## Current state
- Alerts are published to Redis, but the dashboard does not receive them yet.

## Bugs
- [high] Frontend reconnect loop after the API restarts
  description: The alert hook reconnects immediately and indefinitely when the WebSocket closes.

## Next actions
- Add heartbeat pings and exponential reconnect backoff to the WebSocket client (task: Implement WebSocket alerts)

## Important files
- frontend/src/hooks/useAlerts.ts: Client-side alert subscription and reconnect logic
