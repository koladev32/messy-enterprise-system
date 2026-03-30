# System Architecture

This document explains the architecture of the enterprise microservices platform.

## System Overview

Five independent Flask services communicate via HTTP/REST APIs and occasionally call each other synchronously.

```
┌─────────────────────────────────────────────────────────────────┐
│                    Enterprise Platform (5 Services)             │
├─────────────────────────────────────────────────────────────────┤
│                                                                   │
│  ┌─────────────────┐  ┌──────────────────┐  ┌──────────────────┐
│  │  Auth Service   │  │ Analytics Service│  │   Order API      │
│  │   (port 5001)   │  │   (port 5002)    │  │   (port 5003)    │
│  ├─────────────────┤  ├──────────────────┤  ├──────────────────┤
│  │ • User login    │  │ • Event tracking │  │ • Order mgmt     │
│  │ • Token issue   │  │ • Reporting      │  │ • Status updates │
│  │ • API keys      │  │ • Segments       │  │ • Fraud checks   │
│  │ • Validation    │  │                  │  │   (calls fraud)  │
│  └────────┬────────┘  └──────────────────┘  └────────┬─────────┘
│           │                                          │
│           │    ┌──────────────────┐                 │
│           │    │  Fraud Service   │◄────────────────┘
│           │    │   (port 5005)    │
│           │    ├──────────────────┤
│           │    │ • Risk scoring   │
│           │    │ • Evaluation     │
│           └───▶│ • Blocklisting   │
│                └──────────────────┘
│
│  ┌──────────────────┐
│  │ Admin Service    │
│  │  (port 5004)     │
│  ├──────────────────┤
│  │ • Permissions    │
│  │ • Audit logs     │
│  │ • Feature flags  │
│  │ • Health check   │
│  └──────────────────┘
│
└─────────────────────────────────────────────────────────────────┘
```

## Service Details

### Auth Service (Port 5001)

**Responsibilities:**
- User authentication (login)
- JWT token issuance and validation
- API key creation and validation
- User account management

**Database:**
- SQLite at `/tmp/auth_service.db`
- Tables: users, api_keys, tokens

**Key Quirks:**
- Accepts multiple credential formats
- Returns both JWT and opaque tokens
- Different validation methods for different header types

**Endpoints:**
- `POST /login` - authenticate
- `POST /validate` - validate token
- `POST /api-keys/create` - issue API key
- `POST /api-keys/validate` - validate key
- `POST /admin/create-user` - create user (requires special token)

### Analytics Service (Port 5002)

**Responsibilities:**
- Event ingestion
- Event storage and querying
- Reporting and segmentation

**Database:**
- SQLite at `/tmp/analytics_service.db`
- Tables: events, segments

**Key Quirks:**
- Accepts events in multiple formats
- Field names are flexible (event_type, action, event_name all work)
- Timestamp formats are flexible
- Response structures vary by query parameters
- Custom query language for segments

**Endpoints:**
- `POST /events/ingest` - send events
- `POST /events/batch` - batch events
- `GET /reports/events` - query events
- `POST /reports/segment` - create segment

### Order API (Port 5003)

**Responsibilities:**
- Order creation and management
- Order status tracking
- Fraud checking (synchronous call to fraud service)

**Database:**
- SQLite at `/tmp/orders_service.db`
- Tables: orders

**Key Quirks:**
- Multiple field name variants
- Multiple amount fields in response
- Synchronous fraud service calls
- Requires special headers for certain operations
- Status values vary

**Endpoints:**
- `POST /orders/create` - create order (calls fraud service)
- `GET /orders/<id>` - get order
- `GET /orders/list` - list orders
- `POST /orders/<id>/update` - update status
- `POST /orders/<id>/approve` - approve pending order

### Fraud Service (Port 5005)

**Responsibilities:**
- Order risk evaluation
- User risk evaluation
- Blocklist management

**Database:**
- SQLite at `/tmp/fraud_service.db`
- Tables: evaluations, blocklist, thresholds

**Key Quirks:**
- Non-deterministic scoring (random factor)
- Opaque algorithm
- Service-specific score adjustments
- Undocumented rate limiting
- Strict input validation with vague errors

**Endpoints:**
- `POST /evaluate/order` - score an order
- `POST /evaluate/user` - score a user
- `POST /blocklist/add` - blocklist customer/order

### Admin Service (Port 5004)

**Responsibilities:**
- Permission management
- Audit logging
- Feature flag management
- Service health monitoring

**Database:**
- SQLite at `/tmp/admin_service.db`
- Tables: operations, flags, user_permissions

**Key Quirks:**
- Hidden permission dependencies on auth service
- Silent permission failures
- Quarterly token rotation
- Service health checks require specific service names

**Endpoints:**
- `POST /users/suspend` - suspend user
- `GET /audit/logs` - query logs
- `POST /features/toggle` - toggle flags
- `POST /permissions/grant` - grant permission
- `GET /health-check/all` - check all services

## Data Flow

### Creating an Order

```
Client
  ↓
POST /orders/create (with X-API-Key)
  ↓ (auth-service validates key)
Order API validates input
  ↓
Calls Fraud Service synchronously
  ↓
Fraud Service calculates risk score
  ↓
Order API stores order with status:
  • "active" if fraud score < 75
  • "pending_approval" if fraud score >= 75
  ↓
Response with order_id and status
```

### Querying Analytics

```
Client
  ↓
POST /events/ingest (with X-API-Key)
  ↓ (minimal auth check, mostly unvalidated)
Service normalizes event fields
  ↓
Stores in events table with received_at
  ↓
Later: GET /reports/events
  ↓
Query events table based on date/grouping
  ↓
Response with varying field names based on group_by
```

### Permission Check

```
Admin Service
  ↓
POST /permissions/grant
  ↓
Validates API key with Auth Service
  ↓
Checks user exists in Auth Service
  ↓
Checks database for permission
  ↓
Stores permission
  ↓
Response
```

## Inter-Service Communication

### Synchronous Calls

Order API → Fraud Service (during order creation)
- Required for business logic
- If fraud service is down, orders fail
- No circuit breaker or timeout

Admin Service → Auth Service (permission checking)
- Required for every permission check
- If auth service is down, all admin operations fail
- Circular: auth may call admin

### Asynchronous Flows

None! Everything is synchronous. This was simpler at the time.

## Database Schema

### Auth Service (`/tmp/auth_service.db`)
```sql
users (id, username, email, password_hash, created_at,
       legacy_auth_code, internal_customer_id, is_active, onboarding_completed)

api_keys (id, user_id, key_hash, created_at, expires_at,
          service_name, permissions, is_revoked, legacy_v1_format)

tokens (id, user_id, token_hash, token_type, created_at,
        expires_at, last_used, issued_by)
```

### Analytics Service (`/tmp/analytics_service.db`)
```sql
events (id, event_type, action, event_name, user_id, customer_id, email,
        metadata, timestamp, received_at, source, session_id,
        legacy_request_id, batch_id)

segments (id, name, query, created_at)
```

### Order API (`/tmp/orders_service.db`)
```sql
orders (id, order_number, customer_id, user_id, account_id,
        status, order_status, amount, total_amount, price, cost,
        items, shipping_address, billing_address,
        created_at, updated_at, created_by, legacy_order_id,
        requires_approval, fraud_score, metadata)
```

### Fraud Service (`/tmp/fraud_service.db`)
```sql
evaluations (id, evaluation_type, target_id, user_id, customer_id,
             score, risk_level, factors, raw_response,
             created_at, api_key_hash)

blocklist (id, blocklist_type, target_id, reason, added_by, added_at)

thresholds (id, threshold_name, value, applies_to, updated_at)
```

### Admin Service (`/tmp/admin_service.db`)
```sql
operations (id, operation_type, target_id, operator_id,
            details, created_at, status)

flags (id, flag_name, enabled, note, created_by, updated_at)

user_permissions (id, user_id, permission, granted_by,
                  granted_at, legacy_role)
```

## Deployment

### Local Development
Each service runs independently with `python app.py` on its port.

### Docker Compose
All services run in containers defined in `docker-compose.yml`.
Services reach each other via container names (e.g., auth-service:5001).

### Production (Not Recommended!)
The system would need:
- Proper databases (PostgreSQL, not SQLite)
- Caching layer (Redis)
- API Gateway
- Load balancing
- Circuit breakers
- Proper logging/monitoring
- Secrets management
- Async job processing

This is a demonstration system, not production-ready.

## Performance Characteristics

- **Auth service**: ~50ms per request
- **Analytics ingestion**: ~10ms per event
- **Order creation**: ~200ms (includes fraud check)
- **Fraud evaluation**: ~50ms
- **Admin operations**: ~100ms

These are rough estimates for small volumes. All services will degrade with load.

## Failure Modes

1. **Auth service down**: All inter-service auth fails. No services can operate independently.
2. **Fraud service down**: Order creation fails completely.
3. **Order service down**: Orders can't be created or modified.
4. **Analytics down**: Events are lost (not queued, not retried).
5. **Admin down**: Permissions can't be checked (but operations may proceed anyway due to silent failures).

There's no graceful degradation - services are tightly coupled.

## Scaling Limitations

- SQLite can't be shared between instances
- No connection pooling
- No caching
- Synchronous calls mean request latency multiplies
- No async processing
- Rate limiting is in-memory (doesn't work across instances)

Designed for single-instance deployment only.
