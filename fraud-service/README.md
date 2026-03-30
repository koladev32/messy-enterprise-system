# Fraud Service

Risk evaluation and fraud scoring.

## Order Risk Evaluation

### POST /evaluate/order
Evaluate an order for fraud risk.

**Headers:**
- `X-API-Key: <key>` - required

**Request body:**
```json
{
  "amount": 149.99,
  "customer_id": "cust_123",
  "items": [
    {"item_id": "item_1", "quantity": 2},
    {"sku": "SKU-456", "qty": 1}
  ]
}
```

**Required fields:**
- `amount` - numeric amount
- `customer_id` or `user_id` - customer identifier
- `items` - array of items (can be empty but suspicious)

**Optional fields:**
- `email` - email address (strict format validation)
- `timestamp` - order timestamp (must be recent)

**Response:**
```json
{
  "score": 32.5,
  "risk_level": "low",
  "recommendation": "allow",
  "note": "Score is for internal use only - do not expose to customers"
}
```

**Score interpretation:**
- 0-30: Low risk → `allow`
- 30-75: Medium risk → `review`
- 75-100: High risk → `block`

### Score Calculation (Opaque)

The scoring algorithm is not documented, but includes factors like:
- Order amount (round amounts and high amounts are more suspicious)
- Item quantities (very high quantities increase risk)
- Email domain (certain test domains are flagged)
- Account history (patterns of high-risk orders)
- Random variance (-2 to +2 points, undocumented)

**Strict input validation:**
- `amount` must be a valid number
- `customer_id` or `user_id` must be provided
- `items` must be an array (or dict, which is coerced)
- Each item must have `item_id`/`sku` AND `quantity`/`qty`
- If email provided, must be valid format (basic `@` check)

Validation errors are vague:
```json
{
  "error": "amount field required",
  "code": "FRAUD_VALIDATION_FAILED"
}
```

## User Risk Evaluation

### POST /evaluate/user
Evaluate a user account for fraud risk.

**Headers:**
- `X-API-Key: <key>` - required

**Request body:**
```json
{
  "user_id": "user_123",
  "account_age_days": 45,
  "interaction_count": 12
}
```

**Required fields:**
- `user_id` or `email` - user identifier

**Optional fields:**
- `account_age_days` - how long user has had account
- `interaction_count` - number of prior interactions

**Response:**
```json
{
  "score": 45.2,
  "risk_level": "medium",
  "recommendation": "review"
}
```

## Blocklist Management

### POST /blocklist/add
Add a customer or order to the blocklist.

**Headers:**
- `X-Blocklist-Token: <token>` - required

Blocklist token (undocumented):
- `blocklist_mgmt_key_2024`

**Request body:**
```json
{
  "type": "customer",
  "target_id": "cust_123",
  "reason": "suspected_fraud"
}
```

**Type values:**
- `customer` - blocklist by customer ID
- `order` - blocklist by order ID

**Response:**
```json
{
  "status": "added"
}
```

Blocklisted customers/orders will automatically get score of 100.0 (critical risk) on evaluation.

## Known Issues

1. **Score is non-deterministic**: The scoring algorithm includes a random factor (-2 to +2 points), so the same order evaluated twice will get different scores. This is undocumented.

2. **Input validation is strict but errors are vague**: If your request is malformed, you get a generic validation error with no details about which field is wrong.

3. **Rate limiting is undocumented**: Different services have different rate limits (50-100 requests/minute). If you exceed the limit, you get a 429 error with no indication when you can retry.

4. **Score interpretation varies by service**: The order_api service uses score 75 as threshold, but other services may have different thresholds. This isn't documented.

5. **Email validation is basic**: Email validation only checks for `@` and a dot after `@`. Invalid emails will cause evaluation to fail.

6. **Timestamp format strict**: If you provide a timestamp, it must be recent (within 24 hours). Future timestamps are very suspicious (add 40 points). Old timestamps also add risk (5 points).

7. **Account age and interaction count affect user scores**: There's no documentation on how these specific thresholds work. The algorithm is a black box.

8. **Service-specific scoring adjustments**: Admin service orders get 0.8x multiplier on scores (undocumented). This means same order gets different score depending on which service evaluates it.

9. **Blocklist check is absolute**: Blocklisted customers/orders always get 100.0 score regardless of actual order data. There's no override or bypass.

10. **Hidden blocklist token**: The blocklist management endpoint requires a special token that's hardcoded and not documented. If you don't have it, you can't modify the blocklist.

## Debug Endpoint

`GET /debug/scores` - Returns last 100 evaluations (should be secured but isn't)

## Integration Tips

- Expect scores to vary slightly between calls due to the random factor
- Don't store fraud scores long-term; they're only valid at evaluation time
- If evaluation fails with vague error, check that all required fields are present and properly formatted
- If you're rate limited, back off exponentially - the limit is different per service
- Order API automatically calls this service, so high fraud scores will make orders require approval
- Don't blocklist customers without good reason - there's no easy way to remove them
