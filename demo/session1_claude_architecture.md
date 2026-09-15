## Goal
Detect fraudulent card transactions in real time and alert analysts within 2 seconds of scoring.

## Requirements
- [non_functional] Score each transaction within 200ms (p95)
- [non_functional] Push fraud alerts to the analyst dashboard within 2 seconds of scoring
- [functional] Analysts can mark an alert as confirmed fraud or a false positive

## Constraints
- [security] Never write card numbers or other personal data to logs
- [technical] Run on a single PostgreSQL instance for the MVP

## Decisions
- key: database.primary
  decision: Use PostgreSQL for the payments ledger
  value: PostgreSQL
  reason: The system processes concurrent card transactions and needs row-level locking and strong consistency
  alternatives: SQLite, MongoDB

## Tech stack
- React 18 (framework)
- FastAPI (framework)
- PostgreSQL 16 (database)
- Python 3.12 (language)
- scikit-learn (library)

## Tasks
- [done] Design the system architecture
- [pending] Implement the transaction scoring API
- [pending] Implement JWT authentication
  related_files: backend/auth.py
- [pending] Add alert acknowledgement UI
  related_files: frontend/src/components/Alerts.jsx

## Important files
- backend/main.py: FastAPI app and routes
- backend/scoring.py: scikit-learn model that scores each transaction
