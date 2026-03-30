"""
Analytics Service - Event tracking and reporting.

Quirks:
- Events can be sent with 'event_type' or 'action' or 'event_name' (all different behaviors)
- Some fields are required only sometimes
- Timestamp formats differ between endpoints
- User identification uses either user_id, customer_id, or email depending on context
- Reports endpoint is inconsistent with ingestion
"""

from flask import Flask, request, jsonify
import sqlite3
import json
from datetime import datetime, timedelta
import hashlib

app = Flask(__name__)

DB_PATH = '/tmp/analytics_service.db'

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    # Events table - with many optional fields
    c.execute('''CREATE TABLE IF NOT EXISTS events (
        id INTEGER PRIMARY KEY,
        event_type TEXT,
        action TEXT,
        event_name TEXT,
        user_id TEXT,
        customer_id TEXT,
        email TEXT,
        metadata TEXT,
        timestamp TIMESTAMP,
        received_at TIMESTAMP,
        source TEXT,
        session_id TEXT,
        legacy_request_id TEXT,
        batch_id TEXT
    )''')

    # Segments table - for reporting
    c.execute('''CREATE TABLE IF NOT EXISTS segments (
        id INTEGER PRIMARY KEY,
        name TEXT,
        query TEXT,
        created_at TIMESTAMP
    )''')

    conn.commit()
    conn.close()

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

@app.route('/health', methods=['GET'])
def health():
    return jsonify({'status': 'ok'})

@app.route('/events/ingest', methods=['POST'])
def ingest_events():
    """
    Ingest events. Accepts both single events and batches.

    CONFUSING:
    - Can send single event as object or wrapped in "event" key
    - Can send array of events in "events" key or "batch" key
    - event_type, action, event_name all work but mean different things
    - Timestamp can be Unix timestamp, ISO 8601, or milliseconds (sometimes)
    """
    data = request.get_json() or {}

    # Figure out what format was sent
    events_to_process = []

    if isinstance(data, list):
        # Array of events
        events_to_process = data
    elif 'events' in data:
        events_to_process = data['events']
    elif 'batch' in data:
        # Legacy format
        events_to_process = data['batch']
    elif 'event' in data:
        # Single event wrapped
        events_to_process = [data['event']]
    else:
        # Assume the whole object is a single event
        events_to_process = [data]

    api_key = request.headers.get('X-API-Key')
    service_token = request.headers.get('Authorization', '').replace('Bearer ', '')

    if not api_key and not service_token:
        return jsonify({'error': 'Missing authentication'}), 401

    conn = get_db()
    inserted = 0

    for event in events_to_process:
        # Normalize timestamp - try multiple formats
        ts = event.get('timestamp')
        if ts:
            try:
                # Try Unix timestamp (seconds)
                if isinstance(ts, (int, float)) and ts > 1000000000:
                    ts = datetime.fromtimestamp(ts)
                # Try milliseconds
                elif isinstance(ts, (int, float)):
                    ts = datetime.fromtimestamp(ts / 1000)
                # Try ISO string
                elif isinstance(ts, str):
                    ts = datetime.fromisoformat(ts.replace('Z', '+00:00'))
            except:
                ts = datetime.utcnow()
        else:
            ts = datetime.utcnow()

        # Support multiple user ID field names
        user_id = event.get('user_id') or event.get('customer_id') or event.get('uid')
        customer_id = event.get('customer_id') or event.get('cid')
        email = event.get('email') or event.get('user_email')

        # Support multiple event type field names
        event_type = event.get('event_type') or event.get('action') or event.get('event_name')

        if not event_type:
            continue

        # Store everything, even fields we don't understand
        metadata = json.dumps({k: v for k, v in event.items()
                              if k not in ['event_type', 'action', 'event_name', 'user_id',
                                          'customer_id', 'email', 'timestamp', 'session_id']})

        conn.execute('''INSERT INTO events (event_type, action, event_name, user_id,
                        customer_id, email, metadata, timestamp, received_at, session_id)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                     (event.get('event_type'), event.get('action'), event.get('event_name'),
                      user_id, customer_id, email, metadata, ts, datetime.utcnow(),
                      event.get('session_id')))
        inserted += 1

    conn.commit()
    conn.close()

    return jsonify({'inserted': inserted}), 200

@app.route('/events/batch', methods=['POST'])
def batch_ingest():
    """
    Alternative batch endpoint - same functionality but different request format.

    Requires: batch_id in request body (undocumented requirement)
    """
    data = request.get_json() or {}

    batch_id = data.get('batch_id') or request.headers.get('X-Batch-Id')
    if not batch_id:
        # Some clients pass it as query param
        batch_id = request.args.get('batch_id', f'batch_{datetime.utcnow().timestamp()}')

    events = data.get('data', [])

    conn = get_db()
    inserted = 0

    for event in events:
        event['batch_id'] = batch_id
        ts = event.get('timestamp', datetime.utcnow())

        user_id = event.get('user_id') or event.get('customer_id')
        event_type = event.get('event_type') or event.get('action')

        metadata = json.dumps(event)

        conn.execute('''INSERT INTO events (event_type, user_id, metadata, timestamp,
                        received_at, batch_id)
                        VALUES (?, ?, ?, ?, ?, ?)''',
                     (event_type, user_id, metadata, ts, datetime.utcnow(), batch_id))
        inserted += 1

    conn.commit()
    conn.close()

    return jsonify({'batch_id': batch_id, 'events_received': inserted}), 202

@app.route('/reports/events', methods=['GET'])
def get_events_report():
    """
    Get events report. Parameters are inconsistent with ingestion.

    Query params: start_date, end_date (or date_from, date_to - inconsistent)
    Format: ISO 8601 (but also accepts YYYY-MM-DD, but also Unix timestamps work sometimes)
    Group by: user_id or customer_id (but the field names in response vary)
    """
    # Try multiple parameter names
    start_date = request.args.get('start_date') or request.args.get('date_from')
    end_date = request.args.get('end_date') or request.args.get('date_to')
    group_by = request.args.get('group_by', 'user_id')

    # Normalize dates - very forgiving
    try:
        if start_date:
            if start_date.isdigit():
                start_date = datetime.fromtimestamp(int(start_date))
            else:
                start_date = datetime.fromisoformat(start_date.replace('Z', '+00:00'))
        else:
            start_date = datetime.utcnow() - timedelta(days=30)

        if end_date:
            if end_date.isdigit():
                end_date = datetime.fromtimestamp(int(end_date))
            else:
                end_date = datetime.fromisoformat(end_date.replace('Z', '+00:00'))
        else:
            end_date = datetime.utcnow()
    except:
        return jsonify({'error': 'Invalid date format'}), 400

    conn = get_db()

    # Inconsistent response format based on group_by
    if group_by == 'user_id':
        rows = conn.execute('''SELECT user_id, COUNT(*) as event_count, event_type
                              FROM events
                              WHERE timestamp >= ? AND timestamp <= ?
                              GROUP BY user_id, event_type''',
                           (start_date, end_date)).fetchall()
        # Return with inconsistent field names
        result = [{
            'userId': row['user_id'],  # camelCase
            'count': row['event_count'],
            'eventType': row['event_type']
        } for row in rows]
    else:
        rows = conn.execute('''SELECT customer_id, COUNT(*) as event_count
                              FROM events
                              WHERE timestamp >= ? AND timestamp <= ?
                              GROUP BY customer_id''',
                           (start_date, end_date)).fetchall()
        # Different field names than above
        result = [{
            'customer_id': row['customer_id'],  # snake_case
            'total_events': row['event_count']
        } for row in rows]

    conn.close()
    return jsonify({
        'results': result,
        'period': {
            'from': start_date.isoformat(),
            'to': end_date.isoformat()
        },
        'note': 'Field names vary by group_by parameter'
    }), 200

@app.route('/reports/segment', methods=['POST'])
def create_segment_report():
    """
    Create a segment report using a custom query.

    The query format is undocumented - it's our own query language that no one uses.
    Most people just guess.
    """
    data = request.get_json() or {}

    name = data.get('name')
    query = data.get('query')  # This is a custom query format, not SQL

    if not name or not query:
        return jsonify({'error': 'Missing name or query'}), 400

    # Parse our custom query format (undocumented)
    # Format: "event_type:page_view user_id:* timestamp:>2026-01-01"
    try:
        result = _execute_custom_query(query)
    except Exception as e:
        return jsonify({'error': f'Query error: {str(e)}'}), 400

    conn = get_db()
    conn.execute('INSERT INTO segments (name, query, created_at) VALUES (?, ?, ?)',
                 (name, query, datetime.utcnow()))
    conn.commit()
    conn.close()

    return jsonify({
        'segment_id': hashlib.md5(f'{name}{datetime.utcnow()}'.encode()).hexdigest(),
        'name': name,
        'user_count': len(result),
        'sample_users': result[:10]
    }), 201

def _execute_custom_query(query):
    """Parse our bizarre custom query format."""
    # This is intentionally opaque and poorly designed
    conn = get_db()

    parts = query.split()
    conditions = []

    for part in parts:
        if ':' in part:
            field, value = part.split(':', 1)
            if value == '*':
                continue
            elif value.startswith('>'):
                conditions.append(f"{field} > '{value[1:]}'")
            elif value.startswith('<'):
                conditions.append(f"{field} < '{value[1:]}'")
            else:
                conditions.append(f"{field} = '{value}'")

    where_clause = ' AND '.join(conditions) if conditions else '1=1'
    sql = f"SELECT DISTINCT user_id FROM events WHERE {where_clause}"

    try:
        rows = conn.execute(sql).fetchall()
        conn.close()
        return [row['user_id'] for row in rows if row['user_id']]
    except Exception as e:
        conn.close()
        raise ValueError(f"Query failed: {str(e)}")

@app.route('/debug/events', methods=['GET'])
def debug_events():
    """Debug endpoint - returns all events. Should be secured but isn't."""
    limit = request.args.get('limit', 100, type=int)
    conn = get_db()
    events = conn.execute('SELECT * FROM events LIMIT ?', (limit,)).fetchall()
    conn.close()
    return jsonify([dict(e) for e in events]), 200

if __name__ == '__main__':
    init_db()
    app.run(host='0.0.0.0', port=5002, debug=True)
