# Docker Quick Start

Run the entire enterprise microservices platform with a single command.

## Prerequisites

- Docker and Docker Compose installed
- ~2GB disk space for images and volumes

## Run Everything

```bash
docker-compose up
```

That's it! All five services will start automatically:
- Auth Service: http://localhost:5001
- Analytics Service: http://localhost:5002
- Order API: http://localhost:5003
- Admin Service: http://localhost:5004
- Fraud Service: http://localhost:5005

## Run in Background

```bash
docker-compose up -d
```

Then check logs:
```bash
docker-compose logs -f          # All services
docker-compose logs -f auth-service
docker-compose logs -f order-api
```

## Test the System

Once running, in another terminal:
```bash
pip install requests
python test_integration.py
```

Or manually:
```bash
# Check all services are up
curl http://localhost:5001/health
curl http://localhost:5002/health
curl http://localhost:5003/health
curl http://localhost:5004/health
curl http://localhost:5005/health
```

## Stop Services

```bash
docker-compose down
```

## Clean Up Everything

```bash
# Stop and remove containers
docker-compose down

# Also remove volumes (databases)
docker-compose down -v

# Remove images
docker-compose down -v --rmi all
```

## Rebuild Images

If you modify the code:
```bash
docker-compose up --build
```

Or just rebuild specific service:
```bash
docker-compose build auth-service
docker-compose up auth-service
```

## View All Running Containers

```bash
docker-compose ps
```

## Access Container Shell

```bash
docker-compose exec auth-service bash
docker-compose exec order-api bash
```

## Check Database Files

Databases are stored in Docker volumes:
```bash
# List volumes
docker volume ls

# Inspect volume
docker volume inspect messy-enterprise-system_auth-db
```

## Environment Variables

Services automatically use Docker service names for inter-service communication:
- `auth-service` instead of `localhost:5001`
- `fraud-service` instead of `localhost:5005`
- etc.

This is set up in `docker-compose.yml` via environment variables.

## Troubleshooting

### "Port already in use"
```bash
# Check what's using the port
lsof -i :5001

# Either kill it or change docker-compose ports
```

### Services failing to start
```bash
docker-compose logs auth-service
```

### Containers keep restarting
```bash
# Check the logs for errors
docker-compose logs
```

### Need to see all output
```bash
docker-compose up --no-log-prefix
```

## Development with Docker

### Update code and reload
```bash
docker-compose up --build
```

Services run with `FLASK_ENV=development` so changes should auto-reload in most cases. For full reload:
```bash
docker-compose restart
```

### Run commands in container
```bash
docker-compose exec auth-service python -c "import requests; print(requests.__version__)"
```

### Check environment variables
```bash
docker-compose exec order-api env | grep SERVICE
```

## What's Happening

1. **docker-compose up** starts 5 services
2. Each service:
   - Builds from `Dockerfile`
   - Gets unique container name
   - Maps a port (5001-5005)
   - Uses named Docker volume for database
   - Connects to `enterprise` network
   - Has dependencies set up so they start in order
3. Services can reach each other via service names (not localhost)
4. All ports accessible from host machine

## Next Steps

- Read `INTEGRATION_GUIDE.md` for API usage
- Check `QUIRKS_AND_GOTCHAS.md` for pain points
- Review `test_integration.py` for example code
