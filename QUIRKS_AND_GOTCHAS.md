# Quirks and Gotchas - The Enterprise Mess Explained

This document catalogs all the frustrating and confusing behaviors built into this enterprise platform. None of these are bugs - they're features of a real-world messy legacy system.

## Authentication & Authorization Quirks

### Multiple Credential Formats
**The Problem**: Different endpoints accept credentials in different ways, sometimes all at once.

- `/login` accepts: `username`/`password` OR `user_email`/`passwd` OR headers `x-username`/`x-password`
- `/validate` accepts: `Authorization: Bearer <jwt>` OR `X-Token: <opaque>` OR `X-Internal-Id: <id>`
- Different validation logic for each method

**Why This Exists**: Legacy support. Old code used different field names and header conventions. Rather than migrate, the service accepts all of them.

**Impact**:
- Clients can't rely on consistent error messages
- You don't know if your auth failed due to invalid credentials or wrong format
- Hard to debug when client A works but B doesn't

### The API Key Confusion
**The Problem**: API key response includes both `api_key` and `service_secret` fields with identical values.

```json
{
  "api_key": "abcd1234...",
  "service_secret": "abcd1234..."
}
```

**Why This Exists**: Different internal services were written expecting different field names. Rather than unify them, the API returns both.

**Impact**:
- Integrators don't know which field to use
- Documentation mentions both but doesn't explain they're the same
- Passing the wrong field name silently fails in some services

### Admin Token That Changes Quarterly
**The Problem**: The `/admin/create-user` endpoint requires `X-Service-Token: super-secret-admin-token-that-changes-quarterly` header.

This token actually changes every quarter, and updates are communicated via email to service owners. There's no central registry, no automatic rotation, no warning before expiry.

**Why This Exists**: "Security through obscurity" was the original intent, but it became a maintenance nightmare instead.

**Impact**:
- Integration breaks unexpectedly every 3 months
- No way to know when it changed until your code breaks
- Emergency tokens are issued ad-hoc via email
- Different teams may have different current token values

## API Inconsistencies

### Multiple Field Name Variants for Same Concept

The system accepts multiple field names for the same thing throughout:

| Concept | Names | Services |
|---------|-------|----------|
| Customer ID | `customer_id`, `user_id`, `account_id`, `uid`, `cid` | All |
| Amount | `amount`, `total_amount`, `price`, `cost` | Order API, Fraud |
| Status | `status`, `order_status`, `state` | Order API |
| Event Type | `event_type`, `action`, `event_name` | Analytics |
| Quantity | `quantity`, `qty` | Order API |
| Item ID | `item_id`, `id`, `sku` | Order API |
| Timestamp | Various formats | All |

**Why This Exists**: Different teams wrote different services. Some added support for legacy names to maintain backward compatibility. This proliferated.

**Impact**:
- Can't predict which names will work
- Response field names don't match request field names
- Easy to make mistakes: pass `user_id` but response uses `customer_id`
- No clear canonical form

### Response Structures That Change Based on Parameters

**The Problem**: Analytics `/reports/events` endpoint returns different field names based on the `group_by` parameter:

```bash
# group_by=user_id returns camelCase with eventType
GET /reports/events?group_by=user_id
# { "userId": "...", "count": 42, "eventType": "..." }

# group_by=customer_id returns snake_case with no event info
GET /reports/events?group_by=customer_id
# { "customer_id": "...", "total_events": 150 }
```

**Why This Exists**: Different endpoints were written at different times by different people. Nobody enforced consistency.

**Impact**:
- Client code must handle multiple response shapes
- Hard to use type-safe languages (TypeScript, Go, etc.)
- Testing is more complex
- Documentation must list all variants

### Timestamp Format Chaos

The system accepts timestamps in multiple formats and interprets them liberally:

- Unix timestamps (seconds): `1704067200`
- Unix timestamps (milliseconds): `1704067200000`
- ISO 8601: `"2026-03-30T12:00:00Z"`
- ISO with timezone: `"2026-03-30T12:00:00+00:00"`
- Various other formats it tries to parse

**Why This Exists**: Services were written independently with different time handling. Rather than enforce a standard, they became forgiving.

**Impact**:
- 1000x off-by-one errors are possible
- Timestamp ambiguity in data
- Hard to trace timeline of events
- Some services normalize, others don't

## Fraud Service Quirks

### Non-Deterministic Scoring
**The Problem**: The fraud service includes a random factor (-2 to +2 points) in its scoring algorithm.

```
score = base_score + random(-2, 2)
```

**Why This Exists**: Probably an accident. Someone added random noise for testing and forgot to remove it.

**Impact**:
- Same order evaluated twice gets different scores
- You can't cache fraud scores reliably
- Fraud decisions aren't reproducible
- If you retry a failed request, it may now pass (or fail worse)

### Opaque Scoring Algorithm
**The Problem**: The exact fraud scoring logic is not documented. You can infer factors, but the formula is a black box.

```python
if amount > 10000:
    score += 15.0
elif amount > 5000:
    score += 8.0

# ...plus other undocumented factors
```

**Why This Exists**: Security through obscurity / fear of gaming the system.

**Impact**:
- Can't predict fraud scores
- Can't explain fraud decisions to customers
- Hard to debug why an order was blocked
- Integration tests are unreliable

### Service-Specific Scoring Adjustments
**The Problem**: Orders evaluated by different services get different fraud scores.

```python
if service_name == 'admin_service':
    score *= 0.8  # Admin service orders get 20% lower scores
```

This is undocumented and not mentioned in the code comments anywhere obvious.

**Impact**:
- Same order has different fraud scores depending on caller
- Calling from admin service might allow orders that order_api would block
- Inconsistent security decisions
- Can't implement fraud review based on scores alone

### Vague Validation Errors
**The Problem**: When fraud evaluation fails, errors are intentionally vague:

```json
{
  "error": "amount field required",
  "code": "FRAUD_VALIDATION_FAILED"
}
```

Instead of:
```json
{
  "error": "amount must be a number, got: 'not a number'",
  "errors": {
    "amount": "must be numeric"
  }
}
```

**Why This Exists**: Fear of helping fraudsters understand the validation rules.

**Impact**:
- Hard to debug integration issues
- Trial-and-error development
- "Works on my machine" problems
- Support tickets saying "your API doesn't work" with no explanation

## Order API Mess

### Multiple Amount Fields in Response
**The Problem**: Order details response includes multiple amount-like fields:

```json
{
  "amount": 99.99,
  "total_amount": 99.99,
  "price": null,
  "cost": null
}
```

They're supposed to be the same, but rounding differences can cause discrepancies.

**Why This Exists**: Different parts of the system use different names. Rather than unify, all fields are returned.

**Impact**:
- Which field should you use for calculations?
- Can you assume they're equal?
- What if they differ?

### Status Naming Inconsistency
**The Problem**: Orders have both `status` and `order_status` fields that should be identical.

Some callers only check `status`, others only check `order_status`. Sometimes they drift out of sync due to bugs.

**Why This Exists**: Legacy code migration. Old system called it `order_status`, new code calls it `status`. Both are updated for compatibility.

**Impact**:
- Must check both fields to be safe
- Bugs where one is updated but not the other
- Hard to know the true status

### Hidden Fraud Service Dependency
**The Problem**: Creating an order synchronously calls the fraud service.

```python
# In order creation:
fraud_response = requests.post(FRAUD_SERVICE_URL, ...)
```

If fraud service is slow or down, order creation fails. This dependency is undocumented.

**Why This Exists**: Fraud checks needed to run before accepting order. Built as synchronous call for simplicity.

**Impact**:
- Cascading failures: fraud service down → order API down
- Slow fraud service → slow orders
- Order creation latency is unpredictable
- No fallback if fraud service fails
- No circuit breaker or timeout handling

### Admin Override Header Required for Certain Operations
**The Problem**: To approve certain orders or change status from `pending_approval`, you need `X-Admin-Override` header.

But this header's requirements are not clearly documented. Different services use different names and values.

**Why This Exists**: Permission model evolved. Some operations gated on headers to restrict access.

**Impact**:
- 403 errors with unclear fix
- Hard to debug permission issues
- Need to ask admins for special header values
- No way to test without special access

## Admin Service Chaos

### Permission System with Hidden Dependencies
**The Problem**: Permission checking depends on undocumented auth service state.

```python
def check_permission(user_id, permission):
    # Must exist in auth service (undocumented requirement)
    auth_response = requests.post(AUTH_SERVICE_URL + '/validate', ...)
    if auth_response.status_code != 200:
        return False  # User doesn't exist!

    # Then check database...
```

A user can have database permissions but still be denied if auth service thinks they don't exist.

**Why This Exists**: Permission checking was centralized in admin service but also depends on auth service user status.

**Impact**:
- Permission failures for no obvious reason
- Permission checks require auth service to be up
- Circular dependency: admin needs auth, auth queries admin
- Hard to debug: need to check two services

### Silent Permission Failures
**The Problem**: If you lack audit log permissions, the endpoint returns empty list instead of 403.

```python
if not has_permission:
    return jsonify({'logs': []}), 200  # Silent failure!
```

**Why This Exists**: Early feedback said "don't return 403 for sensitive operations, it leaks that something exists." So they return empty data instead.

**Impact**:
- Can't tell if you lack permissions or there's just no data
- Debugging is harder
- "Zero logs" could mean "no activity" or "you're not allowed"

### Quarterly Token Rotation
**The Problem**: Multiple operations require special tokens that rotate every quarter:

- Feature flag toggle: `X-Feature-Token`
- Permission granting: `X-Approval-Code`
- Blocklist management: `X-Blocklist-Token`

Rotation is announced via email, not automated. There's usually a backup token for emergencies.

**Why This Exists**: "Security" (albeit weak - hardcoded values in code aren't really secure).

**Impact**:
- Infrastructure code breaks every 3 months
- No warning of expiration
- Emergency workarounds during rotation
- Different teams may have different token values
- Causes production incidents

## Analytics Service Weirdness

### Custom Query Language Nobody Uses
**The Problem**: The segment reporting uses a custom query format:

```
event_type:page_view user_id:* timestamp:>2026-01-01
```

This format is:
- Not SQL
- Not documented
- Not used elsewhere
- Undocumented syntax

**Why This Exists**: Probably someone's idea for a DSL that never became standard.

**Impact**:
- Clients have to reverse-engineer the format
- Hard to generate queries programmatically
- No validation or helpful error messages
- Most people just guess and try things

### Field Name Flexibility (Too Flexible)
**The Problem**: Analytics accepts `event_type`, `action`, AND `event_name` as event type field names.

But in the database, they're stored in separate columns! This can lead to data inconsistency.

```python
# Different fields in database for same concept
c.execute('''CREATE TABLE IF NOT EXISTS events (
    event_type TEXT,
    action TEXT,
    event_name TEXT,
    ...
)''')
```

**Why This Exists**: Gradual migration from one naming scheme to another, but nobody ever completed it.

**Impact**:
- Data is split across columns
- Reporting queries must check multiple fields
- Not all fields are always populated
- Hard to do analytics on "events"

## General Enterprise Patterns

### Debug Endpoints Shouldn't Exist
**The Problem**: Every service has a `/debug/*` endpoint that returns all data unfiltered.

- `/debug/tokens` - all JWT tokens and refresh tokens
- `/debug/events` - all events
- `/debug/orders` - all orders
- `/debug/permissions` - all permissions
- `/debug/scores` - all fraud evaluations

These should never have been committed to production.

**Why This Exists**: Added for development, forgotten about in production deployment.

**Impact**:
- Complete data exposure
- Security vulnerability
- But... useful for debugging in test environment
- Nobody wants to remove it because it's useful

### Undocumented Rate Limiting
**The Problem**: Rate limits exist but aren't documented. Different services have different limits:

- Auth service: 100 req/min
- Order API: 50 req/min
- Admin service: 10 req/min
- Others: 30 req/min

These are hardcoded, not in config files.

**Why This Exists**: Added to prevent abuse, hardcoded for simplicity.

**Impact**:
- 429 errors with no "Retry-After" header
- No clear remediation strategy
- Different services have inconsistent limits
- Distributed systems will hit limits differently

### Legacy Fields That Won't Go Away
**The Problem**: The system has fields that exist for backward compatibility:

- `x_auth_code` in login response
- `legacy_auth_code` in users table
- `internal_customer_id` used in some flows
- `legacy_role` in permissions

These are never documented, just... exist.

**Why This Exists**: "Someone might still be using it" → code never removed.

**Impact**:
- Confusing API contracts
- Extra data in responses nobody needs
- Harder to understand what's actually used
- Migration frozen in time

## How This Happens in Real Systems

This isn't a contrived mess - it's how real enterprise systems evolve:

1. **Team A** writes auth service with one naming convention
2. **Team B** writes order service with different naming convention
3. Instead of unifying, they add adapters everywhere
4. **Team C** adds analytics with yet another convention
5. Everyone adds debug endpoints for their own debugging
6. Security "improvements" add obscure tokens that rotate quarterly
7. Legacy fields remain "just in case someone uses them"
8. Fraud checks become synchronous dependencies
9. Permission systems become circular (admin depends on auth depends on admin)
10. Documentation lags behind actual behavior
11. Junior developers learn "just try different field names"
12. Nobody wants to refactor because "it works"

The result: a system that works, but is frustrating to integrate with.

## Survival Guide

When working with this system:

1. **Read the source code**, not just documentation
2. **Try multiple field name variants** - the API might accept them
3. **Check timestamps carefully** - they can be in multiple formats
4. **Don't cache fraud scores** - they're non-deterministic
5. **Keep track of rotating tokens** - calendar reminders help
6. **Use `/debug/*` endpoints for troubleshooting** (in dev only!)
7. **Be defensive in client code** - handle multiple response shapes
8. **Document workarounds** - you'll need them
9. **Keep contact info for platform team** - rotating tokens cause emergencies
10. **Write integration tests** - they'll fail when secrets rotate
