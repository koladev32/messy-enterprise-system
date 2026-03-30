# Running the Messy Enterprise System

This guide explains how to run the complete microservices platform locally.

## Prerequisites

- Python 3.9+
- Docker and Docker Compose (optional, for containerized setup)
- pip

## Running Locally (Without Docker)

### 1. Install Dependencies

```bash
pip install -r requirements.txt
```

### 2. Start Each Service in Separate Terminals

**Terminal 1 - Auth Service:**
```bash
cd auth-service
python app.py
```

**Terminal 2 - Analytics Service:**
```bash
cd analytics-service
python app.py
```

**Terminal 3 - Order API:**
```bash
cd order-api
python app.py
```

**Terminal 4 - Admin Service:**
```bash
cd admin-service
python app.py
```

**Terminal 5 - Fraud Service:**
```bash
cd fraud-service
python app.py
```

Each service will start on its respective port (5001-5005).

## Running with Docker Compose

```bash
docker-compose up
```

This will start all five services in containers. They will be available at:
- Auth Service: http://localhost:5001
- Analytics Service: http://localhost:5002
- Order API: http://localhost:5003
- Admin Service: http://localhost:5004
- Fraud Service: http://localhost:5005

## Quick Start Test

Once all services are running:

```bash
python test_integration.py
```

This will:
1. Create a test user
2. Login and get a JWT token
3. Create an API key
4. Test event ingestion
5. Create test orders
6. Test fraud evaluation
7. Check service health

## Cleaning Up

### Stop Docker Services
```bash
docker-compose down
```

### Clear Databases
The services use SQLite databases in `/tmp/`:
```bash
rm -f /tmp/*_service.db
```

## Debugging

### Check Individual Service Health
```bash
curl http://localhost:5001/health
curl http://localhost:5002/health
curl http://localhost:5003/health
curl http://localhost:5004/health
curl http://localhost:5005/health
```

### View Raw Data (Debug Endpoints - Not Secured!)
```bash
# All events in analytics
curl http://localhost:5002/debug/events?limit=100

# All orders
curl http://localhost:5003/debug/orders

# All fraud evaluations
curl http://localhost:5005/debug/scores
```

### Enable Verbose Logging
Set environment variables before starting:
```bash
export FLASK_ENV=development
export FLASK_DEBUG=1
```

Then run:
```bash
python auth-service/app.py
```

### Inspect Databases Directly
```bash
sqlite3 /tmp/orders_service.db
sqlite3 /tmp/auth_service.db
sqlite3 /tmp/analytics_service.db
sqlite3 /tmp/fraud_service.db
sqlite3 /tmp/admin_service.db
```

## Integration Flow

Here's the typical flow through the system:

```
User/Service
    ↓
Auth Service (login/validate)
    ↓
Get API Key / JWT Token
    ↓
┌─→ Analytics Service (send events)
│
├─→ Order API (create order)
│       ↓
│   Fraud Service (evaluate for risk)
│       ↓
│   Order stored with status
│
├─→ Admin Service (manage, monitor)
│       ↓
│   Auth Service (check permissions)
│
└─→ Repeat
```

## Common Issues

### Services Won't Start
- Check Python version: `python --version` (need 3.9+)
- Check dependencies: `pip list | grep -E "Flask|PyJWT|requests"`
- Try: `pip install --upgrade -r requirements.txt`

### Port Already in Use
- Kill existing processes: `lsof -i :5001` and `kill <PID>`
- Or change port in app.py: `app.run(port=5010)`

### Databases Getting Corrupted
- Remove databases: `rm -f /tmp/*_service.db`
- Services will recreate them on startup

### Services Can't Reach Each Other
- Check Docker networking: `docker-compose logs`
- In Docker, services reach each other via service names (auth-service, order-api, etc.)
- Locally, they reach each other via localhost:500X

### Weird Auth Errors
- Check that auth service is running first
- Clear `/tmp/auth_service.db` and start fresh
- Remember: the admin create-user endpoint requires `X-Service-Token` header
- Current token: `super-secret-admin-token-that-changes-quarterly`

### Fraud Scores Keep Changing
- This is expected - fraud service includes random variance
- Same order evaluated twice gets slightly different scores (-2 to +2)

## Performance Notes

- Services use SQLite (not suitable for production)
- All databases are in-memory/local, no persistence between restarts
- No connection pooling or caching
- Synchronous inter-service calls (no async)
- Each request may trigger multiple downstream calls

This is intentionally designed to be simple, not performant.
