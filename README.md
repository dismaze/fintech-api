# Fintech Ledger API

A demo REST API using FastAPI modelling a real-world fintech payment ledger. Built with Python and using an external PostgreSQL, it implements an immutable transaction ledger with a full payment lifecycle, merchant-perspective accounting, and strict business rule enforcement.

---

## Table of Contents

- [Project Structure](#project-structure)
- [Tech Stack](#tech-stack)
- [Database Setup](#database-setup)
- [Docker Setup](#docker-setup)
- [API Reference](#api-reference)
  - [Transaction Lifecycle](#transaction-lifecycle)
  - [Users](#users)
  - [Transactions](#transactions)

---

## Project Structure

| File | Description |
|---|---|
| `main.py` | Application entry point — all models, endpoints, and business logic |
| `Dockerfile` | Builds the Docker image |
| `docker-compose.yml` | Runs the container and injects environment variables from `.env` |
| `.env.example` | Environment variable template — copy to `.env` and fill in your values |
| `requirements.txt` | Python dependencies |
| `create_schema.sql` | Creates the `users` and `transactions` tables and the `updated_at` trigger |
| `create_samples.sql` | Loads sample users and transaction chains for testing |

---

## Tech Stack

| Library | Role |
|---|---|
| **FastAPI** | Web framework — defines all API endpoints, handles routing, and serves the Swagger UI |
| **SQLAlchemy** | ORM — maps Python classes to database tables and generates all SQL queries |
| **Pydantic** | Validates and parses every request body and response payload |
| **psycopg2** | PostgreSQL driver — used by SQLAlchemy to execute queries against the database |
| **Uvicorn** | ASGI server — runs the FastAPI application and handles incoming HTTP connections |

---

## Database Setup

### Prerequisites

- PostgreSQL 14 or higher
- The `pgcrypto` extension (used for `gen_random_uuid()`) — enabled automatically by `create_schema.sql`

### 1. Create the database

```sql
CREATE DATABASE fintech;
```

### 2. Run the schema

```bash
psql $DATABASE_URL -f create_schema.sql
```

This creates two tables:

**`users`** — mutable user profiles.

| Column | Type | Description |
|---|---|---|
| `id` | serial | Internal primary key (never exposed via API) |
| `guid` | uuid | Public identifier |
| `last_name` | varchar | — |
| `first_name` | varchar | — |
| `email_address` | varchar | Unique |
| `active` | boolean | Defaults to true |
| `created_at` | timestamptz | Set on insert |
| `updated_at` | timestamptz | Auto-updated by trigger on every update |

**`transactions`** — immutable ledger. Rows are never modified or deleted.

| Column | Type | Description |
|---|---|---|
| `id` | serial | Internal primary key (never exposed via API) |
| `guid` | uuid | Shared across all transactions in the same chain |
| `parent_transaction_id` | int | Internal FK to the parent transaction |
| `idempotency_key` | varchar | Unique per transaction — used for deduplication |
| `user_id` | int | Internal FK to users |
| `created_at` | timestamptz | Set automatically to NOW() |
| `amount` | numeric(15,2) | Transaction amount |
| `currency` | char(3) | ISO 4217 currency code (e.g. USD, EUR) |
| `fx_rate` | numeric(18,6) | Units of transaction currency per 1 EUR — EUR transactions use `1.0`. To convert to EUR: `eur_amount = amount / fx_rate` |
| `entry_type` | varchar | `CREDIT`, `DEBIT`, or `NULL` for operational states |
| `transaction_type` | varchar | See transaction types below |

### 3. Load sample data (optional)

```bash
psql $DATABASE_URL -f create_samples.sql
```

Loads four users and representative transaction chains:

| User | GUID | Scenario |
|---|---|---|
| Bruce Wayne | `90cb76ea-fbb6-407b-8d95-4326d3458bba` | Complete happy path in EUR |
| Tony Stark | `7b546299-313a-428a-9929-04bf1658c229` | USD transaction with partial refund |
| Diana Prince | `8415aeec-266c-4a93-bfb9-84eada4b2280` | Cancellation (VOID) |
| Peter Parker | `6cfdfda0-3221-414c-9e3a-035dbf12a5d8` | Bank rejection (DECLINED) |

Transaction chains from seed data:

| Chain GUID | User | Scenario |
|---|---|---|
| `550e8400-e29b-41d4-a716-446655440000` | Bruce Wayne | ORDER → AUTH → CAPTURE → SETTLEMENT |
| `a1b2c3d4-e5f6-47a8-b9c0-d1e2f3a4b5c6` | Tony Stark | ORDER → AUTH → CAPTURE → SETTLEMENT → REFUND ($20) |
| `f47ac10b-58cc-4372-a567-0e02b2c3d479` | Diana Prince | ORDER → AUTH → VOID |
| `d9b2f3e4-c5a6-4123-8901-b2c3d4e5f6a7` | Peter Parker | ORDER → DECLINED |

---

## Docker Setup

### Prerequisites

- Docker Desktop installed and running
- A running external PostgreSQL instance

### Environment variables

| Variable | Mandatory | Default | Description |
|---|---|---|---|
| `POSTGRES_HOST` | **yes** | — | PostgreSQL server hostname or IP |
| `POSTGRES_PORT` | **yes** | — | PostgreSQL port |
| `POSTGRES_DB` | **yes** | — | Database name |
| `POSTGRES_USER` | **yes** | — | Database user |
| `POSTGRES_PASSWORD` | **yes** | — | Database password |
| `API_PORT` | no | `8000` | Host port to expose |
| `UVICORN_HOST` | no | `0.0.0.0` | Uvicorn bind address |
| `UVICORN_PORT` | no | `8000` | Port Uvicorn listens on inside the container |
| `UVICORN_WORKERS` | no | `1` | Number of worker processes |
| `UVICORN_RELOAD` | no | — | Set to `true` for dev auto-reload (never in production) |

---

### Option A — Build from source

**Files required:**

```
fintech-api/
├── main.py
├── Dockerfile
├── requirements.txt
├── docker-compose.yml
└── .env.example
```

**1. Configure environment:**

```bash
cp .env.example .env
```

Edit `.env` with your settings:

```env
POSTGRES_HOST=your-db-host
POSTGRES_PORT=5432
POSTGRES_DB=fintech
POSTGRES_USER=postgres
POSTGRES_PASSWORD=your-password

API_PORT=8000

UVICORN_HOST=0.0.0.0
UVICORN_PORT=8000
UVICORN_WORKERS=1
# UVICORN_RELOAD=true
```

**2. Build and run:**

```bash
docker compose up --build
```

Or in the background:

```bash
docker compose up --build -d
```

---

### Option B — Run from pre-built image

**Files required:**

```
fintech-api/
├── fintech-api-1.0.0.tar
├── docker-compose.yml
└── .env.example
```

**1. Load the image:**

```bash
docker load -i fintech-api-1.0.0.tar
```

**2. Configure environment:**

```bash
cp .env.example .env
```

Edit `.env` with your settings (same as Option A).

**3. Run:**

```bash
docker compose up -d
```

No `--build` needed — the image is already loaded.

---

### Verify

Open `http://localhost:8000/docs` — the Swagger UI should load.

### Stopping

```bash
docker compose down
```

---

## API Reference

The API is also fully documented interactively at `http://localhost:8000/docs` (Swagger UI) and `http://localhost:8000/redoc` (ReDoc).

---

### Transaction Lifecycle

#### Valid sequences

```
ORDER_CREATED → AUTHORIZATION → CAPTURE → SETTLEMENT
                             ↘ VOID              ↘ REFUND*
               ↘ DECLINED                        ↘ CHARGEBACK*
```

\* Multiple partial transactions allowed; amount defaults to remaining balance if omitted.

#### Transaction types

| Type | Entry | Terminal | Description |
|---|---|---|---|
| `ORDER_CREATED` | `null` | no | Customer places an order — no money movement |
| `AUTHORIZATION` | `null` | no | Bank reserves funds — no money movement |
| `CAPTURE` | `null` | no | Merchant confirms sale — no money movement yet |
| `SETTLEMENT` | `CREDIT` | no | Cash received in merchant bank account |
| `VOID` | `null` | **yes** | Authorization cancelled before capture |
| `DECLINED` | `null` | **yes** | Bank refused the authorization |
| `REFUND` | `DEBIT` | no | Money returned to customer (partial or full) |
| `CHARGEBACK` | `DEBIT` | no | Bank forcibly withdraws funds (partial or full) |

#### Business rules enforced by the API

- `VOID` and `DECLINED` are terminal — no further transactions can be added to the chain
- `REFUND` and `CHARGEBACK` are mutually exclusive on the same chain
- Total refunds cannot exceed the original `SETTLEMENT` amount
- Total chargebacks cannot exceed the original `SETTLEMENT` amount
- A user cannot be deactivated while any transaction is in progress
- Transactions cannot be created for a disabled user

> **Demo simplification** — in a real environment, `SETTLEMENT` and `CHARGEBACK` would not be API calls. They would arrive as webhooks from the payment processor: the processor notifies your system when funds settle or when a bank initiates a dispute. `DECLINED` is similarly not a separate call but the failure response to an `AUTHORIZATION` request. All transaction types are exposed through a single `POST /transactions` endpoint here for simplicity.

---

### Users

---

#### List users

- **Path:** `GET /users`
- **Parameters:**
  - [optional] `last_name: string` — case-insensitive partial match
  - [optional] `email: string` — exact match
  - [optional] `active: boolean` — filter by active status
- **Returns:** array of user objects
- **Errors:** none

```bash
curl http://localhost:8000/users?last_name=wayne&active=true
```

---

#### Get user

- **Path:** `GET /users/{identifier}`
- **Parameters:**
  - `identifier: uuid or email` — user GUID or email address
- **Returns:** user object
- **Errors:** `404`

```bash
curl http://localhost:8000/users/90cb76ea-fbb6-407b-8d95-4326d3458bba
curl http://localhost:8000/users/bruce.wayne@imnotbatman.com
```

---

#### Create user

- **Path:** `POST /users`
- **Parameters (request body):**
  - `last_name: string`
  - `first_name: string`
  - `email_address: string` — must be a valid email address and unique
  - [optional] `active: boolean` — defaults to `true`
- **Returns:** created user object
- **Errors:** `409` email already in use

```bash
curl -X POST http://localhost:8000/users \
  -H "Content-Type: application/json" \
  -d '{
    "last_name": "Doe",
    "first_name": "Jane",
    "email_address": "jane.doe@example.com"
  }'
```

---

#### Update user

- **Path:** `PATCH /users/{guid}`
- **Parameters:**
  - `guid: uuid` — user public identifier
- **Parameters (request body, all optional):**
  - [optional] `last_name: string`
  - [optional] `first_name: string`
  - [optional] `email_address: string` — must be valid and unique
  - [optional] `active: boolean` — setting to `false` is blocked if transactions are in progress
- **Returns:** updated user object
- **Errors:** `404`, `409` deactivation blocked

Deactivation is blocked if any of the following exist without resolution:
- An `ORDER_CREATED` with no `AUTHORIZATION` or `DECLINED` yet
- An `AUTHORIZATION` with no `CAPTURE` or `VOID` yet
- A `CAPTURE` with no `SETTLEMENT` yet

```bash
curl -X PATCH http://localhost:8000/users/90cb76ea-fbb6-407b-8d95-4326d3458bba \
  -H "Content-Type: application/json" \
  -d '{"active": false}'
```

---

#### Get user transaction history

- **Path:** `GET /users/{identifier}/transactions`
- **Parameters:**
  - `identifier: uuid or email` — user GUID or email address
  - [optional] `transaction_type: string` — filter by type (e.g. `SETTLEMENT`)
  - [optional] `date_from: datetime` — inclusive lower bound (ISO 8601, e.g. `2026-02-01T00:00:00`)
  - [optional] `date_to: datetime` — inclusive upper bound (ISO 8601, e.g. `2026-02-28T23:59:59`)
- **Returns:** array of transaction objects
- **Errors:** `404`

```bash
curl "http://localhost:8000/users/7b546299-313a-428a-9929-04bf1658c229/transactions?transaction_type=SETTLEMENT"
curl "http://localhost:8000/users/tony@starkindustries.com/transactions?transaction_type=SETTLEMENT"
```

---

#### Get user balance

- **Path:** `GET /users/{identifier}/balance`
- **Parameters:**
  - `identifier: uuid or email` — user GUID or email address
- **Returns:** net balance per currency (only `SETTLEMENT`, `REFUND`, and `CHARGEBACK` are counted)
- **Errors:** `404`

```bash
curl http://localhost:8000/users/7b546299-313a-428a-9929-04bf1658c229/balance
curl http://localhost:8000/users/tony@starkindustries.com/balance
```

Response:

```json
{
  "user_guid": "7b546299-313a-428a-9929-04bf1658c229",
  "balances": [
    { "currency": "USD", "balance": "80.00" }
  ]
}
```

> Tony Stark: $100 settled − $20 refunded = $80 net balance.

---

### Transactions

---

#### Create transaction

- **Path:** `POST /transactions`
- **Parameters (request body):**
  - `transaction_type: string` — see [Transaction Types](#transaction-types)
  - [optional] `transaction_guid: uuid` — required for all types **except** `ORDER_CREATED`. The shared chain identifier returned by the `ORDER_CREATED` response.
  - [optional] `idempotency_key: string` — auto-generated if not provided. If provided and already exists, the existing transaction is returned silently.
  - For `ORDER_CREATED` only:
    - `user_guid: uuid` — user this transaction belongs to
    - `amount: decimal` — transaction amount, must be positive
    - `currency: string` — ISO 4217 code, e.g. `USD`, `EUR`
    - [optional] `fx_rate: decimal` — units of transaction currency per 1 EUR. Omit or set to `1.0` for EUR transactions. Required for non-EUR currencies.
    - [optional] `guid: uuid` — chain identifier, auto-generated if not provided, must be unique
  - For `REFUND` and `CHARGEBACK` only:
    - [optional] `amount: decimal` — partial amount. If omitted, defaults to the full remaining balance.
- **Returns:** created transaction object
- **Errors:** `403` disabled user, `404` user or chain not found, `409` chain closed / duplicate step / REFUND+CHARGEBACK conflict / already fully refunded or chargedback, `422` invalid type / wrong sequence / amount exceeds balance

**Start a new transaction (`ORDER_CREATED`):**

```bash
curl -X POST http://localhost:8000/transactions \
  -H "Content-Type: application/json" \
  -d '{
    "transaction_type": "ORDER_CREATED",
    "user_guid": "90cb76ea-fbb6-407b-8d95-4326d3458bba",
    "amount": 49.99,
    "currency": "EUR",
    "fx_rate": 1.0
  }'
```

**Progress through the transaction's chain (use `guid` from the response above):**

```bash
curl -X POST http://localhost:8000/transactions \
  -H "Content-Type: application/json" \
  -d '{
    "transaction_type": "AUTHORIZATION",
    "transaction_guid": "550e8400-e29b-41d4-a716-446655440000"
  }'
```

**Partial refund:**

```bash
curl -X POST http://localhost:8000/transactions \
  -H "Content-Type: application/json" \
  -d '{
    "transaction_type": "REFUND",
    "transaction_guid": "a1b2c3d4-e5f6-47a8-b9c0-d1e2f3a4b5c6",
    "amount": 20.00
  }'
```

**Full refund (amount omitted — defaults to remaining balance):**

```bash
curl -X POST http://localhost:8000/transactions \
  -H "Content-Type: application/json" \
  -d '{
    "transaction_type": "REFUND",
    "transaction_guid": "a1b2c3d4-e5f6-47a8-b9c0-d1e2f3a4b5c6"
  }'
```

---

#### List transactions

- **Path:** `GET /transactions`
- **Parameters:**
  - [optional] `user_guid: uuid` — filter by user
  - [optional] `currency: string` — filter by currency code
  - [optional] `transaction_type: string` — filter by type
  - [optional] `entry_type: string` — `DEBIT` or `CREDIT`
  - [optional] `accounting_only: boolean` — `true` returns only money-moving transactions (`SETTLEMENT`, `REFUND`, `CHARGEBACK`); `false` returns only operational ones
  - [optional] `date_from: datetime` — inclusive lower bound (ISO 8601, e.g. `2026-02-01T00:00:00`)
  - [optional] `date_to: datetime` — inclusive upper bound (ISO 8601, e.g. `2026-02-28T23:59:59`)
- **Returns:** array of transaction objects ordered by `created_at`
- **Errors:** `404` if `user_guid` provided and not found

```bash
curl "http://localhost:8000/transactions?accounting_only=true&currency=USD"
```

---

#### Get transaction

- **Path:** `GET /transactions/{idempotency_key}`
- **Parameters:**
  - `idempotency_key: string` — unique transaction identifier returned in every POST response
- **Returns:** transaction object
- **Errors:** `404`

```bash
curl http://localhost:8000/transactions/e8b83921-6893-41c3-8f0a-37e4c5b62719
```

---

#### Get transaction chain

- **Path:** `GET /transactions/chain/{guid}`
- **Parameters:**
  - `guid: uuid` — chain identifier shared across all transactions in the same chain
- **Returns:** array of all transactions in the chain, ordered chronologically
- **Errors:** `404`

```bash
curl http://localhost:8000/transactions/chain/a1b2c3d4-e5f6-47a8-b9c0-d1e2f3a4b5c6
```

Response:

```json
[
  { "transaction_type": "ORDER_CREATED",  "amount": "100.00", "entry_type": null,     "currency": "USD" },
  { "transaction_type": "AUTHORIZATION",  "amount": "100.00", "entry_type": null,     "currency": "USD" },
  { "transaction_type": "CAPTURE",        "amount": "100.00", "entry_type": null,     "currency": "USD" },
  { "transaction_type": "SETTLEMENT",     "amount": "100.00", "entry_type": "CREDIT", "currency": "USD" },
  { "transaction_type": "REFUND",         "amount": "20.00",  "entry_type": "DEBIT",  "currency": "USD" }
]
```

---

## Not Production-Ready

This is a demo project. The following would be required before deploying to a real environment.

- **No authentication or authorization** — any caller can read and write all data. In production this is typically enforced at the infrastructure level (AWS API Gateway, Azure API Management, or a reverse proxy) rather than in the application itself.
- **No RBAC** — all authenticated callers would have the same access. A real system would define roles (e.g. read-only, operator, admin) and restrict endpoints accordingly — for example, only admins can create users, only operators can post transactions.
- **No HTTPS** — TLS termination is not configured. In production, a reverse proxy or a load balancer would handle this.
- **Secrets in `.env`** — credentials are stored in a plain file. Production deployments should use a secrets manager (AWS Secrets Manager, HashiCorp Vault, Docker secrets).
- **Currency not validated against ISO 4217** — only the string length (3 chars) is checked. Any three-letter string is accepted.
- **No structured logging** — errors and requests are not logged in a parseable format. Production systems need log aggregation (Datadog, ELK, CloudWatch).
- **No tests** — there are no unit or integration tests. Any change to business logic is unverified.
- **No connection pool tuning** — SQLAlchemy's default pool settings are used. Under load, this will exhaust database connections.