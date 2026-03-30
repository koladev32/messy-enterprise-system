# Integration Guide - Navigating the Enterprise Platform

This guide explains how to actually work with this messy enterprise platform.

## Getting Started

### 1. Create a Test User

First, you need a user in the system. Contact the platform team or use the admin endpoint:

```bash
curl -X POST http://localhost:5001/admin/create-user \
  -H "X-Service-Token: super-secret-admin-token-that-changes-quarterly" \
  -H "Content-Type: application/json" \
  -d '{
    "username": "testuser",
    "email": "test@example.com",
    "password": "password123"
  }'
```

The secret token rotates quarterly. If this doesn't work, ask your admin.

### 2. Login and Get a Token

```bash
curl -X POST http://localhost:5001/login \
  -H "Content-Type: application/json" \
  -d '{
    "username": "testuser",
    "password": "password123"
  }'
```

Response:
```json
{
  "access_token": "eyJ0eXAiOiJKV1QiLCJhbGc...",
  "token_type": "Bearer",
  "refresh_token": "opaque_token_value...",
  "expires_in": 3600
}
```

### 3. Create an API Key

Most service-to-service communication uses API keys instead of JWT tokens.

```bash
curl -X POST http://localhost:5001/api-keys/create \
  -H "Authorization: Bearer eyJ0eXAiOiJKV1QiLCJhbGc..." \
  -H "Content-Type: application/json" \
  -d '{
    "service_name": "my_service",
    "permissions": ["read", "write"]
  }'
```

Response:
```json
{
  "api_key": "generated_api_key_value...",
  "service_secret": "generated_api_key_value...",
  "key_id": "short_hash",
  "expires_at": "2027-03-30T12:00:00"
}
```

**Important**: Both `api_key` and `service_secret` fields contain the same value. Store this securely. Different parts of the system call this field by different names.

## Common Integration Patterns

### Pattern 1: Creating an Order

Orders are managed by the order-api service, but they automatically interact with the fraud service.

```bash
curl -X POST http://localhost:5003/orders/create \
  -H "X-API-Key: your_api_key_here" \
  -H "Content-Type: application/json" \
  -d '{
    "customer_id": "customer_123",
    "amount": 99.99,
    "items": [
      {"item_id": "item_1", "quantity": 2}
    ]
  }'
```

**Response if fraud check passes:**
```json
{
  "order_id": "ORD-1704067200.123",
  "status": "active",
  "amount": 99.99,
  "fraud_check": false
}
```

**If fraud score is high:**
```json
{
  "order_id": "ORD-1704067200.456",
  "status": "pending_approval",
  "amount": 149.99,
  "fraud_check": true
}
```

### Pattern 2: Approving a Fraudulent Order

If an order is in `pending_approval` status, you need a special token to approve it:

```bash
curl -X POST http://localhost:5003/orders/ORD-1704067200.456/approve \
  -H "X-API-Key: your_api_key_here" \
  -H "X-Approver: approver_token_2024" \
  -H "Content-Type: application/json"
```

**Approver tokens:**
- `approver_token_2024`
- `fraud_team_key`
- `risk_mgmt_override`

Ask your fraud team for current valid tokens.

### Pattern 3: Tracking Events

Analytics accepts events in multiple formats. Here's the reliable way:

```bash
curl -X POST http://localhost:5002/events/ingest \
  -H "X-API-Key: your_api_key_here" \
  -H "Content-Type: application/json" \
  -d '{
    "event_type": "purchase",
    "user_id": "customer_123",
    "timestamp": '$(date +%s)',
    "metadata": {
      "amount": 99.99,
      "order_id": "ORD-123"
    }
  }'
```

**Or batch events:**
```bash
curl -X POST http://localhost:5002/events/batch \
  -H "X-API-Key: your_api_key_here" \
  -H "Content-Type: application/json" \
  -d '{
    "batch_id": "batch_2026_03_30_001",
    "data": [
      {"event_type": "page_view", "user_id": "user_123", "timestamp": '$(date +%s)'},
      {"event_type": "click", "user_id": "user_456", "timestamp": '$(date +%s)'}
    ]
  }'
```

### Pattern 4: Checking Service Health

Use the admin service to check if everything is working:

```bash
curl http://localhost:5004/health-check/all?details=true
```

This will show you which services are up and which are down.

## Common Integration Problems

### Problem 1: "Invalid credentials" / 401 errors

**Cause**: Mixing authentication methods

**Solution**:
- For user login: use `/login` endpoint
- For service-to-service: use API keys with `X-API-Key` header
- Don't mix JWT tokens and API keys in the same request

### Problem 2: "Missing fields" errors that don't say which fields

**Cause**: Strict validation on fraud service inputs

**Solution**:
- Make sure `amount` is a number, not a string
- Make sure customer_id or user_id is provided
- Make sure each item has both item_id/sku AND quantity/qty
- Make sure email is in valid format if provided

### Problem 3: 403 errors on order status updates

**Cause**: Order is in pending_approval status, requires special header

**Solution**:
```bash
curl -X POST http://localhost:5003/orders/ORD-123/update \
  -H "X-API-Key: your_api_key_here" \
  -H "X-Admin-Override: true" \
  -H "Content-Type: application/json" \
  -d '{"status": "completed"}'
```

### Problem 4: Different response field names in different endpoints

**Solution**: Different services use different naming conventions
- Order details has both `status` and `order_status` (same value)
- Order details has `amount`, `total_amount`, and `price` fields
- Report responses change field names based on grouping parameter
- Accept that the API is inconsistent and code defensively

### Problem 5: Rate limiting and no clear error

**Cause**: Different services have different undocumented rate limits

**Solution**:
- Add exponential backoff when you get 429 errors
- Start with 50 requests/minute per service
- If you hit limit, back off and wait 60 seconds
- Different services may have different limits

### Problem 6: Tokens and codes changing without warning

**Cause**: Admin tokens, approval codes, and feature flags rotate quarterly

**Solution**:
- Check with your ops team for current tokens
- Email is sent when tokens rotate (check your inbox)
- If you get 401 on admin endpoints, you probably need an updated token
- These are usually communicated via email - stay on the platform team mailing list

## Debugging Tips

### 1. Check raw responses

Most services have `/debug/*` endpoints that shouldn't be there:
- `GET /debug/tokens` (auth service)
- `GET /debug/events` (analytics service)
- `GET /debug/orders` (order-api service)
- `GET /debug/permissions` (admin service)
- `GET /debug/scores` (fraud service)

These are unfiltered - they return everything.

### 2. Enable verbose logging

Run services with `FLASK_ENV=development` and `FLASK_DEBUG=1` to see detailed errors.

### 3. Check the database directly

Databases are stored in `/tmp/`:
- `/tmp/auth_service.db`
- `/tmp/analytics_service.db`
- `/tmp/orders_service.db`
- `/tmp/admin_service.db`
- `/tmp/fraud_service.db`

You can inspect with sqlite3:
```bash
sqlite3 /tmp/orders_service.db "SELECT * FROM orders;"
```

### 4. Read the service code

If documentation is confusing, the source code in each service directory is the actual truth. It's commented with the quirks.

## Quick Reference: Common Headers

```bash
# Authentication
-H "Authorization: Bearer <jwt_token>"
-H "X-API-Key: <api_key>"

# Admin operations
-H "X-Service-Token: super-secret-admin-token-that-changes-quarterly"
-H "X-Admin-Override: true"
-H "X-Approver: approver_token_2024"
-H "X-Feature-Token: feature_ctrl_q1_2026"
-H "X-Approval-Code: APR-2024-Q1-SECRET"
-H "X-Blocklist-Token: blocklist_mgmt_key_2024"

# Special requests
-H "X-Internal-Id: <customer_id>"  # Legacy auth validation
-H "X-Include-Sensitive: true"     # Include fraud scores
-H "X-Batch-Id: <batch_id>"        # For batch operations
```

## Field Name Reference

Because the API uses different field names inconsistently:

| Concept | Field Names | Which Services |
|---------|------------|-----------------|
| Amount | amount, total_amount, price, cost | order-api |
| Customer | customer_id, user_id, account_id | all |
| Item ID | item_id, id, sku | order-api |
| Quantity | quantity, qty | order-api |
| Event Type | event_type, action, event_name | analytics |
| User | user_id, customer_id, uid, email | analytics, fraud |
| Status | status, order_status, state | order-api |
| Timestamp | timestamp, created_at | various |

When in doubt, try multiple variants. The services are usually forgiving.

## Migration Notes

This platform has evolved over time:
- New services try to be clean, but old code still supports legacy formats
- Some "legacy" fields exist just for backward compatibility (like `x_auth_code` in login response)
- You'll see database columns and response fields that aren't used - these are to maintain compatibility with old clients
- Don't expect clean deprecation - old stuff just lives forever

## Support

If something seems broken:
1. Check the service README for that specific service
2. Check if you're using the right authentication headers
3. Try the `/debug/*` endpoint to see raw data
4. Read the service code for the actual behavior
5. Check with your platform team about rotating secrets
