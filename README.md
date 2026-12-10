# PaySplit Backend

**A salary distribution API built with FastAPI and PostgreSQL.**

PaySplit is a backend application that allows users to distribute incoming salary payments across multiple wallets and beneficiaries using configurable split rules.

Users can define how their salary should be allocated, manage their financial destinations, and execute or preview salary distributions through a REST API.

The project focuses on secure authentication, financial data integrity, database transactions, idempotent operations, and a modular provider architecture.

---

## Project Links

| Resource | Link |
|---|---|
| GitHub Repository | [PaySplit](https://github.com/Spectrand11/paysplit) |
| Live API | [https://paysplit-t1pp.onrender.com](https://paysplit-t1pp.onrender.com) |
| Interactive API Documentation | [Swagger UI](https://paysplit-t1pp.onrender.com/docs) |
| OpenAPI Specification | [OpenAPI JSON](https://paysplit-t1pp.onrender.com/openapi.json) |
| Health Check | [Health Endpoint](https://paysplit-t1pp.onrender.com/health) |
| Database Readiness | [Readiness Endpoint](https://paysplit-t1pp.onrender.com/ready) |

## Project Demo

**Demo video:** Coming soon.

The demonstration video will be added here.

---

## 1. Project Overview

Managing incoming salary across different financial obligations can require repetitive manual transfers and calculations.

PaySplit addresses this problem by providing an API through which users can configure salary allocation rules and distribute incoming payments according to those rules.

The general workflow is:

1. A user creates an account and authenticates.
2. The user creates wallets and beneficiaries.
3. The user configures salary split rules.
4. A salary payment is received or simulated through the provider interface.
5. The system evaluates the configured rules.
6. The split engine calculates the allocations.
7. The system records the resulting financial transactions in its ledger.
8. Users can inspect payment records, execution results, and balances.

The backend is designed around financial consistency and traceability rather than treating transfers as simple balance updates.

## 2. Key Features

### Authentication and User Management
- User registration and login.
- JWT-based authentication.
- Argon2id password hashing.
- Email verification.
- Password-reset functionality.
- Logout and token invalidation.
- Current-user endpoint.
- Protected routes and ownership checks.

### Wallet Management
- Create and manage wallets.
- Track wallet balances.
- Associate financial resources with their owners.

### Beneficiary Management
- Create and manage beneficiaries.
- Maintain beneficiary information for salary allocation.

### Salary Split Rules
- Create fixed-amount split rules.
- Create percentage-based split rules.
- Manage user-defined salary allocation rules.

### Salary Processing
- Salary account provisioning through a provider adapter.
- Development/test salary payment event simulation.
- Salary payment records.
- Split previews.
- Manual split execution.
- Idempotency protection for manual execution.

### Financial Ledger
- Double-entry ledger foundation.
- Debit and credit postings.
- Integer minor-unit monetary representation.
- Currency-aware financial records.
- Financial reconciliation support.

### Provider Architecture
- Provider adapters for salary accounts and payment events.
- Transfer provider abstraction.
- Email delivery abstraction.
- Simulated provider implementations for development and testing.

---

## 3. Technology Stack

| Technology | Purpose |
|---|---|
| Python | Main programming language |
| FastAPI | REST API framework |
| PostgreSQL | Relational database |
| Neon | Managed PostgreSQL hosting |
| SQLAlchemy | Database ORM and persistence |
| Alembic | Database schema migrations |
| Pydantic | Request validation and data schemas |
| JWT | Authentication tokens |
| Argon2id | Password hashing |
| Render | Backend deployment |
| Pytest | Automated testing |
| OpenAPI / Swagger UI | API specification and interactive documentation |
| Git / GitHub | Version control and source-code hosting |

### Why These Technologies?

**Python** provides a readable and flexible foundation for implementing application and financial business logic.

**FastAPI** provides typed API development, request validation, dependency injection, and automatically generated OpenAPI documentation.

**PostgreSQL** provides relational integrity and transactional guarantees important for financial operations.

**SQLAlchemy** handles database interaction through ORM models and database sessions.

**Alembic** manages database schema changes through version-controlled migrations.

**Pydantic** validates incoming requests and defines structured API data contracts.

**JWT and Argon2id** provide token-based authentication and secure password hashing.

**Render and Neon** provide managed application deployment and PostgreSQL hosting.

---

## 4. Architecture

The application is organized into separate layers to keep HTTP handling, business logic, persistence, and external provider integrations independent.

```text
                 Client
                   |
                   v
             FastAPI Routers
                   |
                   v
           Authentication and
            Authorization
                   |
                   v
             Application
               Services
                   |
          +--------+--------+
          |                 |
          v                 v
     SQLAlchemy         Provider
       Models           Adapters
          |                 |
          v                 v
      PostgreSQL       External Services
          |
          v
     Financial Ledger
```

### Main Project Structure

```text
app/
├── core/
│   └── Configuration, security, dependencies and errors
│
├── models/
│   └── SQLAlchemy database models
│
├── providers/
│   └── Email, salary and transfer provider adapters
│
├── routers/
│   └── HTTP API endpoints
│
├── services/
│   └── Authentication, wallet, salary, ledger and split logic
│
└── schemas/
    └── Request and response validation models

alembic/
└── Database migrations

tests/
└── Automated tests

main.py
└── Application entry point
```

---

## 5. Authentication and Security

PaySplit uses JWT-based authentication.

The authentication workflow is:

1. A user registers with an email address and password.
2. The password is hashed using Argon2id before storage.
3. The user completes email verification.
4. The user logs in and receives an access token.
5. The token is supplied with protected API requests.
6. The backend validates the token and identifies the authenticated user.

Additional security measures include:

- Expiring JWT access tokens.
- Credential-version claims for token invalidation.
- Hashed email verification and password-reset tokens.
- Single-use verification and reset tokens.
- Generic verification and password-reset request responses.
- User ownership checks on financial resources.
- Protected financial routes requiring an active, verified user.

JWT access tokens are short-lived. Logout and password reset invalidate previously issued tokens through the credential-version mechanism.

---

## 6. Financial Integrity

Financial operations require consistent and traceable records.

PaySplit incorporates several mechanisms to support this:

**Double-entry ledger:** Financial postings use debit and credit entries to maintain balanced accounting records.

**Integer monetary representation:** Amounts are stored in integer minor units rather than floating-point values to avoid common floating-point precision problems.

**Currency awareness:** Financial records maintain an explicit currency.

**Idempotent execution:** Manual split execution uses idempotency keys to prevent duplicate processing of the same request.

**Concurrency protection:** Database-level transaction and locking mechanisms help protect financial operations from conflicting concurrent execution.

**Provider event deduplication:** Previously processed provider events are checked to prevent duplicate payment processing.

---

## 7. How to Exercise the API

The deployed API can be explored without installing any software.

### Step 1: Open Swagger UI

Visit:

[https://paysplit-t1pp.onrender.com/docs](https://paysplit-t1pp.onrender.com/docs)

Swagger UI displays the available API endpoints, their request methods, parameters, schemas, and response structures.

### Step 2: Register a User

Find:

`POST /auth/register`

Click **Try it out** and use a test request:

```json
{
  "email": "your-test-email@example.com",
  "password": "YourDisposablePassword123!",
  "full_name": "Test User"
}
```

Click **Execute**.

A successful registration should return `201 Created` and the newly created user's information.

Use an email address you control if you intend to complete email verification.

### Step 3: Log In

Find:

`POST /auth/login`

Enter the same email and password.

A successful login returns an access token.

The token is used to authenticate subsequent protected requests.

### Step 4: Authorize Swagger UI

1. Click the **Authorize** button near the top of Swagger UI.
2. Enter the access token in the authorization field.
3. Follow the field's expected format; when Swagger handles the Bearer prefix automatically, enter the raw token without quotation marks.
4. Click **Authorize**.
5. Close the authorization dialog.

Swagger will now include the authentication credentials in requests to protected endpoints.

### Step 5: Retrieve the Current User

Find:

`GET /auth/me`

Click **Try it out**, then **Execute**.

A successful authenticated request returns the current user's information with `200 OK`.

This verifies that authentication and token-based user identification are working.

### Step 6: Explore Other API Features

Swagger UI organizes the remaining endpoints into API groups.

Explore the available operations for:

| API Group | What You Can Explore |
|---|---|
| Authentication | Registration, login, verification, password reset and logout |
| Wallets | Wallet creation and management |
| Beneficiaries | Beneficiary creation and management |
| Split Rules | Fixed and percentage-based allocation rules |
| Salary Accounts | Salary account operations |
| Salary Payments | Payment records and processing |
| Split Executions | Previewing and executing salary distributions |
| Ledger | Financial postings and transaction records |

For each endpoint:

1. Expand the endpoint.
2. Inspect its description and request schema.
3. Click **Try it out**.
4. Supply the required request data.
5. Click **Execute**.
6. Inspect the HTTP status code and response body.

Use the schemas displayed by Swagger UI as the source of truth for request fields and required values.

**Important:** Financial endpoints that require email verification must be exercised with a verified account. Email delivery depends on the configured email provider.

### OpenAPI Specification

The machine-readable OpenAPI specification is available at:

[https://paysplit-t1pp.onrender.com/openapi.json](https://paysplit-t1pp.onrender.com/openapi.json)

This specification can be imported into compatible API clients and documentation tools.

---

## 8. Local Installation and Setup

### Requirements

- Python 3.12+
- PostgreSQL 14+
- Git

### Clone the Repository

```bash
git clone https://github.com/Spectrand11/paysplit.git

cd paysplit
```

### Create a Virtual Environment

```bash
python -m venv .venv
```

Activate it:

Linux/macOS:

```bash
source .venv/bin/activate
```

Windows:

```powershell
.venv\Scripts\activate
```

### Install Dependencies

```bash
pip install -r requirements.txt
```

### Configure Environment Variables

Copy the example environment file:

```bash
cp .env.example .env
```

Configure the required values in `.env`.

At minimum, provide:

```dotenv
DATABASE_URL=your_postgresql_database_url
JWT_SECRET_KEY=your_random_secret_key_of_at_least_32_characters
```

Additional configuration may be required for email delivery and provider integrations.

Never commit `.env` or expose database credentials, JWT secrets, or provider credentials.

### Apply Database Migrations

```bash
alembic upgrade head
```

### Start the Application

```bash
python -m uvicorn main:app --reload
```

The local API will be available at:

- API: http://localhost:8000
- Swagger UI: http://localhost:8000/docs
- ReDoc: http://localhost:8000/redoc
- OpenAPI JSON: http://localhost:8000/openapi.json

---

## 9. Salary Provider Simulation

PaySplit includes a development/test salary-provider simulation.

It allows salary payment events to be exercised without connecting to a real payment provider.

For development/test environments, configure:

```dotenv
ENVIRONMENT=development
SALARY_PAYMENT_SIMULATION_ENABLED=true
SALARY_PAYMENT_SIMULATION_TOKEN=use-a-random-development-token
```

The simulation endpoint is:

`POST /provider/salary-payments/events`

The simulation is disabled outside development/test environments.

It is not a replacement for a production provider integration or real webhook signature verification.

Real Paystack integration has not been implemented.

---

## 10. Testing

The project includes automated tests covering application behavior, authentication, API functionality, and financial integrity.

The test suite uses PostgreSQL and isolated temporary schemas.

Use a dedicated test database or Neon test branch. Do not run tests against production data.

Run the tests:

```bash
pytest -q
```

Run Python compilation checks:

```bash
python -m compileall -q app tests
```

Check migration consistency:

```bash
alembic check
```

The previously verified test result was **113 passing tests** against an isolated Neon PostgreSQL branch.

---

## 11. Deployment

PaySplit is deployed using:

- **Application hosting:** Render
- **Database hosting:** Neon PostgreSQL

### Live Deployment

Base URL:

https://paysplit-t1pp.onrender.com

Available endpoints:

- API documentation: https://paysplit-t1pp.onrender.com/docs
- OpenAPI specification: https://paysplit-t1pp.onrender.com/openapi.json
- Health check: https://paysplit-t1pp.onrender.com/health
- Database readiness: https://paysplit-t1pp.onrender.com/ready

The readiness endpoint currently confirms that the application can connect to its deployment database.

### Render Configuration

```text
Build command:
pip install -r requirements.txt

Start command:
python -m uvicorn main:app --host 0.0.0.0 --port $PORT

Health check path:
/ready
```

The deployment requires environment variables such as:

- `DATABASE_URL`
- `JWT_SECRET_KEY`
- `ENVIRONMENT`
- `DEBUG`

Production email delivery requires the appropriate SMTP configuration.

Database migrations must be applied before the application uses the updated schema.

**Deployment note:** The project currently uses Render's free hosting tier. The service may spin down after inactivity, resulting in a delay when the first request wakes it up.

---

## 12. Known Limitations and Future Improvements

PaySplit establishes the backend foundation for salary distribution, but several production integrations and operational capabilities remain future work.

| Area | Current Status |
|---|---|
| Real Paystack integration | Not implemented |
| Real beneficiary transfer integration | Not implemented |
| NIN/BVN and liveness verification | Not implemented |
| Production provider webhook signature verification | Not implemented |
| Production automatic salary-processing scheduler | Not implemented |
| Production email provider | Requires SMTP configuration |
| Production deployment | Currently deployed on Render free tier |

The provider adapter architecture separates external integrations from the core business logic, providing a foundation for implementing these capabilities later.

---

## 13. Tool Choices

The following tools and technologies were used to build, test, and deploy the project.

| Tool | How It Was Used |
|---|---|
| Python | Implementing backend business logic |
| FastAPI | Building REST endpoints and API documentation |
| PostgreSQL | Persistent relational data storage |
| Neon | Managed PostgreSQL database hosting |
| SQLAlchemy | ORM-based database access |
| Alembic | Version-controlled database migrations |
| Pydantic | Request validation and response schemas |
| JWT | User authentication |
| Argon2id | Secure password hashing |
| Pytest | Automated testing and regression checks |
| Render | Hosting the deployed backend |
| Git and GitHub | Source control and project collaboration |
| Codex and OpenCode | AI-assisted development, code exploration, implementation support, and debugging |

AI-assisted development tools were used to support implementation and problem-solving. The resulting application was tested and deployed as a working backend service.

---

## 14. Project Status

PaySplit has been deployed and its interactive API documentation is publicly accessible.

The deployed API supports account registration, authentication, and exploration of its available backend functionality through Swagger UI.

The project demonstrates backend development concepts including REST API design, authentication, relational database persistence, financial transaction modeling, idempotency, database migrations, automated testing, and cloud deployment.

**Explore the live API:**  
[Open PaySplit Swagger Documentation](https://paysplit-t1pp.onrender.com/docs)

**View the source code:**  
[GitHub Repository](https://github.com/Spectrand11/paysplit)