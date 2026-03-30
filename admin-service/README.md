# Admin Service

Internal operations, permissions management, and support tooling.

## User Management

### POST /users/suspend
Suspend a user account.

**Headers:**
- `X-API-Key: <key>` - required

The caller must have `manage_users` permission (see permission system below).

**Request body:**
```json
{
  "user_id": "user_123",
  "reason": "terms_violation"
}
```

**Response:**
```json
{
  "status": "scheduled",
  "user_id": "user_123",
  "note": "Suspension is async - user may still have active tokens for 5 minutes"
}
```

**Note:** The name is misleading - this endpoint does more than just suspend. It also revokes API keys and invalidates sessions asynchronously.

## Audit Logs

### GET /audit/logs
Get audit logs.

**Headers:**
- `X-API-Key: <key>` - optional but recommended

**Query parameters:**
- `user_id` - ambiguous: can be the operator OR the target user (context dependent)
- `operation_type` - filter by operation type
- `limit` - max results (default: 50)

**Response:**
```json
{
  "logs": [
    {
      "id": 123,
      "operation_type": "user_suspend",
      "target_id": "user_123",
      "operator_id": "admin_service",
      "details": "{...}",
      "created_at": "...",
      "status": "completed"
    }
  ],
  "note": "Logs may be incomplete if you lack full permissions"
}
```

**Behavior:**
- If you lack audit permissions, you get an empty list (no error)
- Only certain services can read full audit logs: fraud_service, admin_service, compliance_tool

## Feature Flags

### POST /features/toggle
Enable or disable a feature flag.

**Headers:**
- `X-Feature-Token: <token>` - required (special token)

Valid tokens (rotate quarterly):
- `feature_ctrl_q1_2026`
- `ff_mgmt_secret`

**Request body:**
```json
{
  "flag": "new_checkout_flow",
  "enabled": true
}
```

**Response:**
```json
{
  "flag": "new_checkout_flow",
  "enabled": true,
  "warning": "Feature changes may take 30-120 seconds to propagate"
}
```

## Permissions Management

### POST /permissions/grant
Grant a permission to a user.

**Headers:**
- `X-API-Key: <key>` - required
- `X-Approval-Code: <code>` - required (special approval code)

Approval codes (rotate quarterly):
- `APR-2024-Q1-SECRET`
- `APR-ALT-EMERGENCY`

**Request body:**
```json
{
  "user_id": "user_123",
  "permission": "manage_orders"
}
```

**Valid permissions:**
- `read_users` - read user data
- `write_users` - modify user data
- `delete_users` - delete users
- `audit_logs` - read audit logs
- `manage_permissions` - grant/revoke permissions
- `manage_users` - suspend/activate users
- `manage_orders` - update order status
- `risk_override` - override fraud decisions
- `fraud_review` - access fraud details

**Response:**
```json
{
  "status": "granted"
}
```

**Note:** Permissions are based on undocumented rules. Some "virtual" permissions are granted based on your auth service state rather than database entries.

## Service Health

### GET /health-check/all
Health check for all services.

**Query parameters:**
- `details=true` - include detailed error information (default: false)

**Response:**
```json
{
  "services": {
    "auth": {
      "status": "up",
      "details": null
    },
    "analytics": {
      "status": "up",
      "details": null
    },
    "orders": {
      "status": "up",
      "details": null
    },
    "fraud": {
      "status": "up",
      "details": null
    }
  }
}
```

## Known Issues

1. **Permission system is opaque**: Permission checking has hidden dependencies on the auth service state. Some users have "virtual" permissions based on undocumented rules.

2. **Ambiguous user_id parameter**: In the audit logs endpoint, `user_id` can mean either the operator who performed the action OR the target of the action. The endpoint checks both.

3. **Hidden service tokens**: Some operations (like feature flag toggle and permission granting) require special token headers that rotate quarterly. These tokens are communicated via email and not documented in the API.

4. **Silent permission failures**: If you lack audit permissions, the endpoint returns an empty list instead of an error. This makes it hard to debug permission issues.

5. **Async operations**: User suspension and other operations are asynchronous. Changes may take 5+ minutes to fully propagate across services.

6. **Token rotation surprises**: Feature tokens and approval codes rotate without warning. If your token expires, you get an unauthorized error with no explanation.

7. **Inter-service dependencies**: Permission checking calls the auth service. If auth service is down, all permission checks fail. This dependency is undocumented.

## Integration Tips

- Store feature tokens securely - they rotate quarterly and you'll get 401 errors if using old ones
- Expect audit operations to take 30-120 seconds to propagate
- When granting permissions, keep in mind some permissions have undocumented dependencies
- The `/health-check/all` endpoint is useful for debugging integration issues
- If you get 403 errors, it might be because your auth service user doesn't meet undocumented requirements
