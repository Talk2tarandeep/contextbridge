## Goal
Ship a secure MVP of SentinelPay's payment intent API by the end of the sprint.

## Requirements
- Must support idempotent payment intent creation
- [non_functional] API responses must stay under 300ms at p95

## Decisions
- key: database.primary
  decision: Use PostgreSQL 16 for the payments ledger
  value: PostgreSQL
  reason: Need strong consistency for concurrent transaction processing
  alternatives: MongoDB, DynamoDB
- key: auth.method
  decision: Use JWT bearer tokens for API authentication
  value: JWT
  reason: Stateless, and works well with our multi-service deployment

## Tasks
- [done] Set up the FastAPI project skeleton
- [active] Implement JWT auth middleware
- [blocked] Deploy to staging
  blocked_reason: Waiting on the infra team to provision the staging cluster
- [pending] Write integration tests for payment intents

## Failed attempts
- Polling the payment gateway webhook endpoint every 5 seconds — rejected: too much latency and wasted requests during idle periods.

## Bugs
- [high] Login crashes when the password field is submitted empty

## Next actions
- Write integration tests for the auth middleware (task: Implement JWT auth middleware)

## Tech stack
- PostgreSQL 16 (database)
- FastAPI (framework)

## Important files
- apps/api/routers/payments.py: payment intent creation endpoint
