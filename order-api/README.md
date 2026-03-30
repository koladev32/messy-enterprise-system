# Order API Service

Order management and fulfillment.

## Creating Orders

### POST /orders/create
Create a new order.

**Headers:**
- `X-API-Key: <key>` - required

**Request body:**
```json
{
  "amount": 99.99,
  "customer_id": "cust_123",
  "items": [
    {"item_id": "item_1", "quantity": 2},
    {"sku": "SKU-456", "qty": 1}
  ]
}
```

**Field name variants (all supported):**
- Amount: `amount`, `total_amount`, or `price`
- Customer: `customer_id`, `user_id`, or `account_id`
- Item ID: `item_id`, `id`, or `sku`
- Quantity: `quantity` or `qty`

**Response:**
```json
{
  "order_id": "ORD-1704067200.123",
  "status": "active",
  "amount": 99.99,
  "fraud_check": false,
  "note": "Use order_id for all subsequent operations"
}
```

**Status values:**
- `active` - order accepted, no fraud concerns
- `pending_approval` - fraud score was high, requires approval

## Getting Orders

### GET /orders/<order_id>
Get order details.

**Headers:**
- `X-API-Key: <key>` - required

**Response:**
```json
{
  "order_id": "ORD-123",
  "status": "active",
  "order_status": "active",
  "amount": 99.99,
  "total_amount": 99.99,
  "price": null,
  "customer": "cust_123",
  "items": [...],
  "created_at": "...",
  "updated_at": "...",
  "requires_approval": false,
  "fraud_risk": 32.5
}
```

**Note:** Response includes multiple amount fields (`amount`, `total_amount`, `price`) because different internal systems expect different names. They may have slightly different values depending on rounding.

### GET /orders/list
List orders for a customer.

**Headers:**
- `X-API-Key: <key>` - required

**Query parameters** (any of these):
- `customer_id`
- `user_id`
- `account_id`

**Optional headers:**
- `X-Include-Sensitive: true` - returns fraud scores (default: false)

**Response:**
```json
{
  "orders": [
    {
      "order_id": "ORD-123",
      "status": "active",
      "amount": 99.99,
      "created_at": "...",
      "fraud_score": 32.5
    }
  ]
}
```

## Updating Orders

### POST /orders/<order_id>/update
Update order status.

**Headers:**
- `X-API-Key: <key>` - required
- `X-Admin-Override` - optional, required for certain transitions

**Request body:**
```json
{
  "status": "completed"
}
```

**Status field variants:**
- `status`
- `order_status`
- `state`

**Valid status values** (not fully documented):
- `active` - order is processing
- `pending_approval` - waiting for fraud approval
- `completed` - order fulfilled
- `cancelled` - order cancelled

Some transitions (like approving a `pending_approval` order) require the `X-Admin-Override` header.

## Approving Orders

### POST /orders/<order_id>/approve
Approve a pending order (fraud review passed).

**Headers:**
- `X-API-Key: <key>` - required
- `X-Approver: <approver_token>` - required

Approver tokens are secret and rotate quarterly. Current valid tokens:
- `approver_token_2024`
- `fraud_team_key`
- `risk_mgmt_override`

(Contact your fraud team for current tokens)

## Known Issues

1. **Multiple field name variants**: The API accepts many field name variants for the same concept. This exists for backward compatibility and makes the API confusing.

2. **Fraud checking is automatic**: When you create an order, the fraud service is called automatically. High fraud scores result in `pending_approval` status.

3. **Status naming inconsistency**: We store both `status` and `order_status` fields, but they should have the same value. Different callers use different field names.

4. **Amount field inconsistency**: We return `amount`, `total_amount`, and `price` fields. They should be the same, but rounding differences can cause discrepancies.

5. **Admin override required**: Certain status transitions (particularly approving pending orders) require an undocumented `X-Admin-Override` header. This is mentioned in error messages but the valid token values are secret.

6. **Hidden fraud service dependency**: Order creation calls the fraud service synchronously. If fraud service is down, order creation will fail. This dependency isn't documented.

7. **Customer ID ambiguity**: The system stores customer_id, user_id, AND account_id in the database (sometimes the same value repeated). The mapping between these is unclear.

## Integration Tips

- Always use the `order_id` from the response for subsequent operations
- If you get a 403 error on status updates, you probably need the `X-Admin-Override` header
- The fraud_check in create response is a boolean, but actual fraud scores are only visible with `X-Include-Sensitive` header on list endpoint
- If you're integrating multiple times, be consistent about which customer_id field you use
