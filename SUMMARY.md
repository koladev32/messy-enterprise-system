# Messy Enterprise Microservices System - Summary

A deliberately frustrating but realistic enterprise microservices platform designed to demonstrate real-world integration challenges.

## What This Is

A fully functional Python microservices system consisting of five services that work together, but in a deliberately messy way:

- **Not randomly broken** - everything actually works
- **Realistically annoying** - the kind of annoying that real systems are
- **Educational** - demonstrates why good API design matters
- **Complete** - includes source code, databases, documentation, tests

## The Five Services

### 1. Auth Service (Port 5001)
User authentication and API key management.
- Multiple credential format support (legacy compatibility)
- Returns both JWT and opaque tokens confusingly
- Requires special tokens for admin operations
- Tokens rotate quarterly without warning

### 2. Analytics Service (Port 5002)
Event tracking and reporting.
- Accepts events in multiple formats
- Field names are flexible (event_type, action, event_name all work)
- Custom query language for segments (undocumented)
- Response structures vary by query parameters

### 3. Order API (Port 5003)
Order management with automatic fraud checking.
- Multiple field name variants for same concepts
- Response includes duplicate amount fields
- Synchronously calls fraud service (hidden dependency)
- Status values are inconsistent

### 4. Admin Service (Port 5004)
Internal operations, permissions, audit logs.
- Permission system has hidden dependencies
- Quarterly token rotation
- Silent permission failures (returns empty instead of 403)
- Health checks across all services

### 5. Fraud Service (Port 5005)
Risk evaluation and fraud scoring.
- Non-deterministic scoring (includes random variance)
- Opaque algorithm
- Service-specific score adjustments
- Strict validation with vague error messages

## Quick Start

### Running Locally
```bash
pip install -r requirements.txt

# Terminal 1
python auth-service/app.py

# Terminal 2
python analytics-service/app.py

# Terminal 3
python order-api/app.py

# Terminal 4
python admin-service/app.py

# Terminal 5
python fraud-service/app.py
```

### Running with Docker
```bash
docker-compose up
```

### Test It
```bash
python test_integration.py
```

## Documentation Files

- **README.md** - Overview and quick start
- **RUNNING.md** - How to start services locally or with Docker
- **INTEGRATION_GUIDE.md** - How to actually work with the system
- **QUIRKS_AND_GOTCHAS.md** - Detailed explanation of all the mess
- **ARCHITECTURE.md** - System design and data flow
- **Service READMEs** - Detailed docs for each service

Each service directory also has a README with its specific quirks.

## Key Features / Frustrations

### ✅ What Works
- All services start and respond to requests
- Inter-service communication functions
- Full order creation → fraud check → storage flow
- Event ingestion and reporting
- Permission and audit systems
- Health checks

### ❌ What's Annoying
- Multiple field name variants for same concepts
- Inconsistent response structures
- Vague error messages
- Non-deterministic fraud scoring
- Rotating secret tokens
- Synchronous inter-service dependencies
- Permission systems with hidden dependencies
- Debug endpoints that shouldn't exist

### 📚 What You'll Learn

How to work with messy enterprise systems:
1. **Read source code, not just docs** - actual behavior differs
2. **Try multiple field name variants** - APIs accept many
3. **Handle multiple response shapes** - documentation can't list them all
4. **Deal with circular dependencies** - services call each other
5. **Work around rotating secrets** - they change quarterly
6. **Debug without clear error messages** - be creative
7. **Defensive coding** - assume anything could vary

## File Structure

```
messy-enterprise-system/
├── README.md                      # Overview
├── RUNNING.md                     # How to run
├── INTEGRATION_GUIDE.md           # How to integrate
├── QUIRKS_AND_GOTCHAS.md         # Detailed explanation
├── ARCHITECTURE.md               # System design
├── SUMMARY.md                    # This file
├── requirements.txt              # Python dependencies
├── docker-compose.yml            # Docker setup
├── Dockerfile                    # Container image
├── test_integration.py           # Integration test script
├── .env.example                  # Environment variables
│
├── auth-service/
│   ├── app.py                   # Auth service code
│   └── README.md                # Service-specific docs
│
├── analytics-service/
│   ├── app.py                   # Analytics service code
│   └── README.md                # Service-specific docs
│
├── order-api/
│   ├── app.py                   # Order service code
│   └── README.md                # Service-specific docs
│
├── admin-service/
│   ├── app.py                   # Admin service code
│   └── README.md                # Service-specific docs
│
└── fraud-service/
    ├── app.py                   # Fraud service code
    └── README.md                # Service-specific docs
```

## Common Integration Patterns

### Create a User
```python
# Admin endpoint with special header
POST /admin/create-user
X-Service-Token: super-secret-admin-token-that-changes-quarterly
{
  "username": "user",
  "email": "user@example.com",
  "password": "pass"
}
```

### Login
```python
POST /login
{
  "username": "user",
  "password": "pass"
}
# Returns: JWT token + opaque refresh token + legacy code
```

### Create an Order
```python
POST /orders/create
X-API-Key: your_api_key
{
  "customer_id": "cust_123",
  "amount": 99.99,
  "items": [{"item_id": "item_1", "quantity": 2}]
}
# Automatically calls fraud service
# Response status is "active" or "pending_approval"
```

### Send Events
```python
POST /events/ingest
X-API-Key: your_api_key
{
  "event_type": "purchase",     # or "action" or "event_name"
  "user_id": "user_123",         # or "customer_id" or "uid"
  "timestamp": 1704067200        # or ISO 8601 or milliseconds
}
```

### Check Fraud Score
```python
POST /evaluate/order
X-API-Key: your_api_key
{
  "amount": 149.99,
  "customer_id": "cust_123",
  "items": [{"item_id": "item_1", "quantity": 1}]
}
# Returns: score (0-100), risk_level, recommendation
# WARNING: Score includes random variance!
```

## Troubleshooting

### "Invalid credentials" / 401
- Check which credential format endpoint expects
- Try both JWT and API key headers
- Verify token hasn't expired

### "Missing fields" errors
- Make sure amount is a number, not string
- Provide customer_id or user_id
- Each item needs item_id/sku AND quantity/qty

### 403 Forbidden
- You probably need X-Admin-Override or X-Approver header
- Or a special token (feature token, approval code)
- Check with admins if secrets have rotated

### Service won't start
- Check Python version (need 3.9+)
- Run `pip install -r requirements.txt`
- Port already in use? Kill existing process or change port

### Fraud scores keep changing
- This is expected - algorithm includes random variance
- Don't cache scores - they're not reproducible

## Key Insight

This system represents how many real enterprise platforms evolve:

1. Start simple with consistent design
2. Different teams build different services
3. Merge with different conventions
4. Add legacy support instead of migrating
5. Security measures become opaque tokens
6. Synchronous calls create tight coupling
7. Debug endpoints never get removed
8. Documentation lags behind actual behavior
9. Nobody wants to refactor "working" code
10. New team members learn to work around it

The result: a system that works, but is frustrating to integrate with in ways that feel realistic.

## Why This Matters

Understanding messy systems is as important as understanding clean ones. In your career, you'll encounter:
- Legacy code you didn't write
- APIs with inconsistent field names
- Undocumented requirements
- Rotating secrets
- Circular dependencies
- Silent failures
- Systems that work but are hard to use

This platform teaches you to debug such systems:
- Read source code as source of truth
- Make minimal assumptions
- Test with real data
- Defensive programming
- Detailed logging
- Communication with platform teams

## Using This for Learning

### For API Design
Study why this system is annoying:
- Lack of consistency
- Poor error messages
- Hidden dependencies
- Multiple ways to do the same thing

Then build the opposite.

### For Integration Testing
Use as a realistic target for testing integration code against:
- Multiple field name variants
- Inconsistent response structures
- Rate limiting
- Failing services
- Rotating credentials

### For Architecture
Understand why tightly coupled systems cause pain:
- Auth depends on services
- Services depend on fraud
- Admin depends on auth
- Circular dependencies cause cascading failures

## Advanced Features

The code includes intentional realism:
- Legitimate business logic (fraud scoring, order management)
- Actual database persistence
- Service-to-service HTTP communication
- Rate limiting (undocumented)
- Permission checking with dependencies
- Asynchronous operation tracking
- Debug endpoints
- Legacy field support

Not just random bugs - actual architectural decisions that create friction.

## Contributing / Extending

The platform is designed to be easy to modify:
- Add new services
- Add new endpoints
- Add new quirks
- Create more realistic scenarios
- Test integration patterns

Each service is independent Flask app with clear structure.

## About This Platform

Created as an educational tool to demonstrate:
- Real-world API complexity
- Integration challenges
- How to work with messy systems
- Why good design matters
- Common enterprise patterns (good and bad)

It's not a criticism of any specific platform - it's a generalization of patterns seen in many enterprise systems.

---

**Start with**: `RUNNING.md` to get it running, then `INTEGRATION_GUIDE.md` to see how to use it.

**Deep dive**: `QUIRKS_AND_GOTCHAS.md` explains every frustration in detail.

**Understanding**: `ARCHITECTURE.md` shows how it all fits together.
