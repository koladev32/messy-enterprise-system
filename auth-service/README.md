# Auth Service

User authentication and API key management service.

## Endpoints

### POST /login
Login with username and password.

**Request body:**
```json
{
  "username": "user@example.com",
  "password": "password123"
}
```

**Alternative formats** (legacy support):
- Use `user_email` and `passwd` instead of `username` and `password`
- Use `x-username` and `x-password` headers

**Response:**
```json
{
  "access_token": "jwt_token_here",
  "token_type": "Bearer",
  "refresh_token": "opaque_token",
  "expires_in": 3600,
  "x_auth_code": "legacy_code"
}
```

### POST /validate
Validate a token.

**Headers:**
- `Authorization: Bearer <token>` - for JWT tokens
- `X-Token: <opaque_token>` - for refresh tokens
- `X-Internal-Id: <customer_id>` - legacy method (internal only)

**Response:**
```json
{
  "valid": true,
  "user_id": 123
}
```

### POST /api-keys/create
Create an API key.

**Headers:**
- `Authorization: Bearer <jwt_token>` - required

**Request body:**
```json
{
  "service_name": "my_service",
  "permissions": ["read", "write"]
}
```

**Response:**
```json
{
  "api_key": "key_here",
  "service_secret": "same_as_api_key",
  "key_id": "short_hash",
  "expires_at": "2026-03-30T..."
}
```

Note: Both `api_key` and `service_secret` fields contain the same value. Use whichever your service expects.

### POST /api-keys/validate
Validate an API key.

**Headers (any of these work):**
- `X-API-Key: <key>`
- `Authorization: ApiKey <key>`
- `x-service-token: <key>` (legacy, different behavior)

### POST /admin/create-user
Create a user (admin only).

**Headers:**
- `X-Service-Token: super-secret-admin-token-that-changes-quarterly` - required, not documented

**Request body:**
```json
{
  "username": "newuser",
  "email": "user@example.com",
  "password": "password"
}
```

## Known Issues / Quirks

1. **Multiple credential formats**: The service accepts usernames and passwords in multiple ways (JSON body, headers, different field names). This is legacy support that won't be removed.

2. **X-Internal-Id header**: Some older code still checks this header. It's based on the user's `internal_customer_id` field in the database.

3. **API key creation returns both `api_key` and `service_secret`**: They're the same value. Different internal services expect different field names, so we return both.

4. **Refresh tokens are opaque**: They're stored as hashes. JWT tokens can be validated without calling the service, but refresh tokens require a database lookup.

5. **Admin endpoint is undocumented**: The `/admin/create-user` endpoint requires a special header token that rotates quarterly. Check with the platform team for the current token.

6. **Debug endpoint**: There's a `/debug/tokens` endpoint that shouldn't exist but hasn't been removed. Don't rely on it.

## Integration Notes

- If you're having auth issues, check if you're using the right credential format for your use case
- Some services expect API keys, others expect JWT tokens, some expect both
- The `X-Service-Token` header is used for inter-service communication but the value is opaque
