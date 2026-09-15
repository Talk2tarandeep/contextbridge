## Current state
- The /score endpoint works end to end with the trained model.

## Decisions
- key: auth.method
  decision: Use JWT access tokens for API authentication
  value: JWT
  reason: Stateless, and works well with our multi-service deployment

## Tasks
- [done] Implement the transaction scoring API
  related_files: backend/main.py, backend/scoring.py
- [done] Implement JWT authentication
  related_files: backend/auth.py
- [active] Add alert acknowledgement UI
  related_files: frontend/src/components/Alerts.jsx
- [active] Prototype live alerts with polling
  description: Have the dashboard poll an /alerts endpoint every 5 seconds.

## Next actions
- Wire the polling loop into the dashboard (task: Prototype live alerts with polling)

## Important files
- backend/auth.py: JWT issuing and verification
- frontend/src/components/Alerts.jsx: Alert list UI
