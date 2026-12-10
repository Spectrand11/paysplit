# PaySplit Backend

PaySplit is a FastAPI backend for routing an incoming salary into wallets and beneficiary transfers according to user-defined split rules.

The implementation focuses on authentication, authorization, PostgreSQL persistence, double-entry ledger records, idempotent split execution, and provider-event security.

## Current status

The backend foundation is implemented and verified against PostgreSQL:

- 113 automated tests passing.
- Argon2id password hashing and expiring JWT access tokens.
- Email verification and password-reset flows with hashed, single-use tokens.
- Wallet, beneficiary, salary-account, split-rule, and split-execution APIs.
- Double-entry ledger records with integer minor-unit amounts.
- Manual execution idempotency and concurrency protection.
- Development/test salary-provider simulation with event deduplication.

The salary provider and beneficiary transfer providers are deliberately sandbox implementations. Real Paystack and KYC integrations are not included yet.

## Requirements

- Python 3.12+
- PostgreSQL 14+
- A PostgreSQL database URL available through `DATABASE_URL`

## Local setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Set at least `DATABASE_URL` and a random `JWT_SECRET_KEY` of 32 or more characters in `.env`. Never commit `.env` or provider credentials.

Apply database migrations:

```bash
alembic upgrade head
```

Start the API:

```bash
uvicorn main:app --reload
```

The interactive API documentation is available at:

- `http://localhost:8000/docs`
- `http://localhost:8000/redoc`
- `http://localhost:8000/openapi.json`

## Main API flows

### Authentication

1. `POST /auth/register`
2. `POST /auth/verify-email/request`
3. `POST /auth/verify-email`
4. `POST /auth/login`
5. Send the returned bearer token as `Authorization: Bearer <token>`.
6. Use `POST /auth/password-reset/request` and `POST /auth/password-reset` for recovery.
7. Use `POST /auth/logout` to invalidate the current token.

Verification and reset request responses are generic so they do not reveal whether an email is registered. Development/test email delivery keeps messages in memory; SMTP settings are available for a real email provider.

### Financial setup and execution

Authenticated, verified users can:

- Create and manage wallets.
- Create and manage beneficiaries.
- Create fixed-amount or percentage split rules.
- Provision a salary account through the configured provider adapter.
- Receive a development/test salary-provider event.
- Preview or manually execute a split.
- Inspect salary payments, split executions, balances, and reconciliation results.

For development/test salary events, set:

```dotenv
ENVIRONMENT=development
SALARY_PAYMENT_SIMULATION_ENABLED=true
SALARY_PAYMENT_SIMULATION_TOKEN=use-a-random-development-token
```

The simulation endpoint is `POST /provider/salary-payments/events`. It is disabled outside development/test environments and is not a replacement for a real provider webhook signature verifier.

## Financial and security design

- Passwords are stored as Argon2id hashes, never plaintext.
- JWTs include expiration and a credential-version claim. Logout and password reset invalidate previous tokens.
- Email verification and password-reset records store SHA-256 token hashes, not raw tokens.
- Protected financial routes require an active, email-verified user.
- User ownership is checked on wallets, beneficiaries, salary data, rules, and executions.
- Ledger postings use balanced debit and credit entries.
- Amounts are represented as integer minor units with an explicit currency.
- Manual split idempotency keys are bound to the user, salary payment, and request.
- Provider events are authenticated in simulation mode, deduplicated, and checked against existing payment state.

## Testing

The test suite requires PostgreSQL. Tests create isolated temporary schemas, so use a dedicated test database or Neon test branch rather than production.

```bash
pytest -q
python -m compileall -q app tests
alembic check
```

The current verified result is 113 passing tests against an isolated Neon PostgreSQL branch.

## Deployment

The deployed API is intended to run on Render with Neon PostgreSQL.

- Live API: `https://paysplit-t1pp.onrender.com`
- OpenAPI/Swagger UI: `https://paysplit-t1pp.onrender.com/docs`
- Readiness check: `https://paysplit-t1pp.onrender.com/ready`

Recommended Render configuration:

```text
Build command: pip install -r requirements.txt
Pre-deploy command: alembic upgrade head
Start command: python -m uvicorn main:app --host 0.0.0.0 --port $PORT
Health check path: /ready
```

Render must provide `DATABASE_URL` for the deployment Neon branch and a production `JWT_SECRET_KEY`. Production email delivery also requires the SMTP variables described in `.env.example`. The salary simulation must remain disabled in production; a real provider webhook verifier is required before accepting production salary events.

At the time of writing, the deployment serves `/health` and `/docs`, but `/ready` reports the database as unavailable. The deployment database migration has been applied separately; the Render runtime database environment still needs to be corrected before the live API can process requests.

## Project structure

```text
app/
  core/       configuration, security, dependencies, error handling
  models/     SQLAlchemy models and ledger entities
  providers/  email, salary-account, salary-event, and transfer adapters
  routers/    HTTP API endpoints
  services/   authentication, ledger, salary, wallet, rule, and split logic
  schemas/    request and response models
alembic/      database migrations
tests/        unit, API, financial-integrity, and PostgreSQL-backed tests
```

## Assessment limitations

The following remain integration or delivery work rather than implemented production features:

- Real Paystack/payment-sandbox integration.
- Nigerian KYC (NIN/BVN and liveness) integration.
- A production pay-cycle scheduler.
- Production notifications, downloadable statements, deployment, and demo artifacts.

The provider interfaces isolate these boundaries so they can be implemented without changing the ledger or split engine.

## Tool choices

- FastAPI: typed HTTP API and generated OpenAPI documentation.
- SQLAlchemy and Alembic: PostgreSQL persistence and controlled schema migrations.
- PostgreSQL: transactional constraints, row locking, and production-like financial tests.
- Pydantic: request validation and response contracts.
- Argon2id via `pwdlib`: password protection.
- PyJWT: short-lived signed access tokens with server-side invalidation through credential versions.
- Pytest: regression and financial-integrity testing.
