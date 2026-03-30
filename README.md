# Enterprise Microservices Platform

Internal enterprise platform consisting of five interconnected microservices.

## Services

- **auth-service**: User authentication and API key management (port 5001)
- **analytics-service**: Event tracking and reporting (port 5002)
- **order-api**: Order management system (port 5003)
- **admin-service**: Internal operations and support tools (port 5004)
- **fraud-service**: Risk evaluation and scoring (port 5005)

## Quick Start

```bash
docker-compose up
```

Services will be available at `http://localhost:500X`

## Documentation

See individual service README files in each service directory.

## Integration Notes

- Some endpoints require specific header formats
- API keys and tokens are both used depending on context
- Not all fields are documented in requests
- Check service codebases for actual behavior
