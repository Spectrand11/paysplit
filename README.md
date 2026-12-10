# PaySplit

A salary distribution backend API built with Python and FastAPI.

## Project Links

- **GitHub Repository:** https://github.com/Spectrand11/paysplit
- **Live API:** https://paysplit-t1pp.onrender.com
- **API Documentation (Swagger UI):** https://paysplit-t1pp.onrender.com/docs
- **OpenAPI Specification:** https://paysplit-t1pp.onrender.com/openapi.json
- **Health Check:** https://paysplit-t1pp.onrender.com/health
- **Readiness Check:** https://paysplit-t1pp.onrender.com/ready
- **Project Demo Video:** https://drive.google.com/file/d/141zU8HZOVv_pgTWxBT6IwbBlifjqqz8z/view?usp=drivesdk

## 1. Project Overview

PaySplit is a backend application designed to help users distribute incoming salary payments across multiple wallets and beneficiaries using predefined allocation rules.

The project focuses on backend engineering concepts such as authentication, database management, API design, financial transaction integrity, and modular application architecture.

## 2. Key Features

- User registration and authentication
- JWT-based authentication
- Password hashing and security
- Email verification and password reset
- Wallet management
- Beneficiary management
- Salary split-rule management
- Salary payment processing
- Automatic and manual split execution
- Double-entry ledger foundation
- Audit logging
- Simulated payment provider integrations

## 3. Technology Stack

| Technology | Purpose |
|---|---|
| Python | Main programming language |
| FastAPI | REST API framework |
| PostgreSQL | Relational database |
| SQLAlchemy | ORM and database interaction |
| Alembic | Database migrations |
| Pydantic | Request validation and serialization |
| JWT | Authentication |
| Argon2id | Password hashing |
| Pytest | Automated testing |
| Render | Application deployment |
| Neon | Hosted PostgreSQL database |

## 4. Architecture

The application follows a modular backend architecture.

- **Routes:** Handle incoming HTTP requests.
- **Services:** Contain business logic.
- **Models:** Define database entities.
- **Schemas:** Validate and serialize API data.
- **Database:** Manage persistence and database sessions.
- **Integrations:** Handle external provider interfaces and simulations.

This separation helps keep the application maintainable and makes individual components easier to test.

## 5. Project Structure

The project is organized into separate modules for application routes, business logic, database models, schemas, integrations, migrations, and tests.

## 6. Authentication and Security

The application implements:

- Secure password hashing using Argon2id.
- JWT-based authentication with expiring access tokens.
- Authorization checks for protected resources.
- Email verification functionality.
- Password-reset functionality.
- Session invalidation on logout.

Passwords are not stored in plaintext.

## 7. Financial Integrity

Because PaySplit deals with financial allocation logic, the application incorporates:

- Integer-based monetary amounts to avoid floating-point precision problems.
- A double-entry ledger foundation.
- Idempotency protection for relevant financial operations.
- Transaction management and concurrency controls.
- Audit logging for important operations.

These mechanisms are intended to improve consistency and traceability during financial operations.

## 8. Running the API

The deployed API can be explored through Swagger UI:

https://paysplit-t1pp.onrender.com/docs

To test the API:

1. Open the Swagger documentation.
2. Expand the authentication section.
3. Use `POST /auth/register` to create an account.
4. Use `POST /auth/login` to authenticate.
5. Authorize requests using the returned access token.
6. Test protected endpoints, including `GET /auth/me`.
7. Explore the remaining API endpoints.

The OpenAPI specification is also available at:

https://paysplit-t1pp.onrender.com/openapi.json

## 9. Local Development Setup

### Requirements

- Python 3.11+
- PostgreSQL
- Git

### Clone the repository

```bash
git clone https://github.com/Spectrand11/paysplit.git
cd paysplit
```

### Create a virtual environment

```bash
python -m venv .venv
source .venv/bin/activate
```

### Install dependencies

```bash
pip install -r requirements.txt
```

### Configure environment variables

Create a `.env` file using `.env.example` as a reference.

Configure the database URL, JWT secret, and other required application settings.

### Run database migrations

```bash
alembic upgrade head
```

### Start the application

```bash
uvicorn main:app --reload
```

The local API documentation will be available at:

http://127.0.0.1:8000/docs

## 10. Salary Provider Simulation

The project includes simulated provider integrations for development and testing.

These allow salary-payment events to be exercised without connecting to a real payment provider.

The simulated integration should not be confused with a production payment-processing integration.

## 11. Testing

The project includes an automated test suite using Pytest.

Run the tests with:

```bash
pytest -q
```

The test suite was previously verified with 113 passing tests against an isolated PostgreSQL test environment.

## 12. Deployment

The application is deployed on Render, with PostgreSQL hosted on Neon.

**Deployment configuration:**

- Build command: `pip install -r requirements.txt`
- Start command:

```bash
python -m uvicorn main:app --host 0.0.0.0 --port $PORT
```

The readiness endpoint checks the application's database connectivity.

https://paysplit-t1pp.onrender.com/ready

## 13. Known Limitations and Future Improvements

The current implementation is a backend project and does not yet represent a complete production financial platform.

Some future improvements include:

- Real Paystack integration.
- Production beneficiary transfer integrations.
- Nigerian NIN/BVN identity verification.
- Production webhook signature verification.
- Automated salary-processing scheduling.
- Expanded monitoring and observability.
- CORS configuration for future frontend integration.

Payment provider integrations are currently simulated. No real money transfers are performed by the demo integrations.

## 14. Tool Choices

| Tool | Why it was used |
|---|---|
| Python | Readable and productive backend development |
| FastAPI | API development, validation, and automatic OpenAPI documentation |
| PostgreSQL | Reliable relational data storage |
| SQLAlchemy | Database abstraction and ORM functionality |
| Alembic | Version-controlled database schema migrations |
| Pydantic | Data validation and serialization |
| Pytest | Automated testing |
| Git and GitHub | Version control and source-code management |
| Render | Backend deployment |
| Neon | Hosted PostgreSQL |
| Codex and OpenCode | AI-assisted implementation, debugging, and code exploration |

## 15. Project Status

PaySplit has been implemented and deployed as a working backend API.

The deployed application supports user authentication and multiple salary-distribution-related operations. Its provider integrations remain simulated, with real-world payment integrations and additional production capabilities identified as future improvements.