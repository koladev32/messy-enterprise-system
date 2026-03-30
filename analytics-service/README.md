# Analytics Service

Event ingestion and reporting platform.

## Event Ingestion

### POST /events/ingest
Send events to the analytics system.

**Supports multiple formats:**

Single event:
```json
{
  "event_type": "page_view",
  "user_id": "user123",
  "timestamp": 1704067200,
  "metadata": {"page": "/home"}
}
```

Batch of events:
```json
{
  "events": [
    {"event_type": "click", "user_id": "user123"},
    {"event_type": "page_view", "user_id": "user456"}
  ]
}
```

Or wrapped event:
```json
{
  "event": {
    "event_type": "purchase",
    "user_id": "user123"
  }
}
```

Or array:
```json
[
  {"event_type": "click", "user_id": "user123"},
  {"event_type": "view", "user_id": "user456"}
]
```

### Field Names (Flexible)

The service supports multiple field name variants:
- Event type: `event_type`, `action`, or `event_name` (all treated the same)
- User: `user_id`, `customer_id`, or `uid`
- Email: `email` or `user_email`

### Timestamp Formats

Timestamps can be provided as:
- Unix timestamp (seconds): `1704067200`
- Unix timestamp (milliseconds): `1704067200000`
- ISO 8601 string: `"2026-03-30T12:00:00Z"`

If no timestamp provided, current time is used.

### POST /events/batch
Alternative batch ingestion endpoint.

```json
{
  "batch_id": "batch_2026_03_30_001",
  "data": [
    {"event_type": "click", "user_id": "user123"},
    {"event_type": "view", "user_id": "user456"}
  ]
}
```

Batch ID can be provided:
- In request body as `batch_id`
- In header as `X-Batch-Id`
- In query parameter as `batch_id`
- Or auto-generated if not provided

## Reporting

### GET /reports/events
Get event report.

**Query parameters:**
- `start_date` or `date_from` (ISO 8601 or YYYY-MM-DD or Unix timestamp)
- `end_date` or `date_to` (same formats)
- `group_by` (default: user_id, or customer_id)

**Response structure varies by `group_by` parameter:**

If `group_by=user_id`:
```json
{
  "results": [
    {
      "userId": "user123",
      "count": 42,
      "eventType": "page_view"
    }
  ],
  "period": {
    "from": "2026-02-28T...",
    "to": "2026-03-30T..."
  }
}
```

If `group_by=customer_id`:
```json
{
  "results": [
    {
      "customer_id": "cust_123",
      "total_events": 150
    }
  ]
}
```

Note: Field names change based on grouping parameter.

### POST /reports/segment
Create a segment.

```json
{
  "name": "active_users",
  "query": "event_type:page_view user_id:* timestamp:>2026-01-01"
}
```

**Query format** (custom, undocumented):
- `field:value` pairs separated by spaces
- `*` = wildcard (any value)
- `>` prefix for greater than
- `<` prefix for less than

Example: `event_type:purchase amount:>100 timestamp:>2026-03-01`

Response:
```json
{
  "segment_id": "hash_id",
  "name": "active_users",
  "user_count": 1234,
  "sample_users": ["user1", "user2", ...]
}
```

## Known Issues

1. **Field names are flexible**: We accept multiple field names for the same concept. This was added for legacy support and makes the API confusing.

2. **Timestamp formats**: The service tries to be forgiving about timestamp formats, but this can lead to misinterpretation. Always use ISO 8601 if possible.

3. **Event type naming**: We normalize `event_type`, `action`, and `event_name` to the same field, but response structures vary.

4. **Segment query language**: The query format is custom and poorly documented. Most people discover it by trial and error. SQL-style queries don't work.

5. **Response inconsistency**: When grouping by different fields, the response structure changes. Field names are inconsistent (sometimes camelCase, sometimes snake_case).

6. **Timestamp ambiguity**: When a timestamp is provided, the service tries multiple interpretations (seconds, milliseconds, ISO string). This can occasionally cause off-by-1000x errors.

## Debug Endpoint

`GET /debug/events?limit=100` - Returns all events (should be secured)

## Authentication

Both `/events/ingest` and `/events/batch` accept:
- `X-API-Key` header
- `Authorization: Bearer <token>` header

But don't actually validate them strictly - they're just logged.
