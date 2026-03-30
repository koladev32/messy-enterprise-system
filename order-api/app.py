"""
Order API Service - Order management with legacy cruft.

Quirks:
- Status naming is inconsistent (some use 'pending', 'active', 'completed')
- Others use 'new', 'processing', 'done'
- Legacy fields 'order_status' vs 'status' both exist
- amount vs total_amount vs price vs cost - all different
- Customer identification: customer_id vs user_id vs account_id
- Requires both API key AND specific header for full permissions
"""

from flask import Flask, request, jsonify
import sqlite3
import json
from datetime import datetime
import hashlib
import requests
import os

app = Flask(__name__)

DB_PATH = os.getenv('DB_PATH', '/tmp/orders_service.db')
AUTH_SERVICE_URL = os.getenv('AUTH_SERVICE_URL', 'http://localhost:5001')
FRAUD_SERVICE_URL = os.getenv('FRAUD_SERVICE_URL', 'http://localhost:5005')

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    c.execute('''CREATE TABLE IF NOT EXISTS orders (
        id INTEGER PRIMARY KEY,
        order_number TEXT UNIQUE,
        customer_id TEXT,
        user_id TEXT,
        account_id TEXT,
        status TEXT,
        order_status TEXT,
        amount REAL,
        total_amount REAL,
        price REAL,
        cost REAL,
        items TEXT,
        shipping_address TEXT,
        billing_address TEXT,
        created_at TIMESTAMP,
        updated_at TIMESTAMP,
        created_by TEXT,
        legacy_order_id TEXT,
        requires_approval INTEGER DEFAULT 0,
        fraud_score REAL,
        metadata TEXT
    )''')

    conn.commit()
    conn.close()

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def validate_auth():
    """
    Validate auth. Requires API key, but also respects Authorization header.
    Certain endpoints require BOTH plus a special header.
    """
    api_key = request.headers.get('X-API-Key')
    auth_header = request.headers.get('Authorization', '')

    if not api_key:
        return None, 'API key required'

    # Validate key with auth service
    response = requests.post(f'{AUTH_SERVICE_URL}/api-keys/validate',
                            headers={'X-API-Key': api_key},
                            json={})

    if response.status_code != 200:
        return None, 'Invalid API key'

    return response.json(), None

@app.route('/health', methods=['GET'])
def health():
    return jsonify({'status': 'ok'})

@app.route('/orders/create', methods=['POST'])
def create_order():
    """
    Create an order.

    Fields:
    - amount OR total_amount (both accepted but mean slightly different things)
    - customer_id OR user_id OR account_id (no clear mapping)
    - items: array of {item_id, quantity} OR {sku, qty} (inconsistent)
    """
    auth_data, error = validate_auth()
    if error:
        return jsonify({'error': error}), 401

    data = request.get_json() or {}

    # Support multiple field names for amount
    amount = data.get('amount') or data.get('total_amount') or data.get('price')

    # Support multiple customer ID fields
    customer_id = data.get('customer_id') or data.get('user_id') or data.get('account_id')

    if not amount or not customer_id:
        return jsonify({'error': 'Missing amount or customer_id'}), 400

    # Validate items format
    items = data.get('items', [])
    normalized_items = []

    for item in items:
        normalized = {
            'item_id': item.get('item_id') or item.get('id') or item.get('sku'),
            'quantity': item.get('quantity') or item.get('qty')
        }
        if normalized['item_id'] and normalized['quantity']:
            normalized_items.append(normalized)

    # Call fraud service to check for fraud (may block)
    fraud_response = requests.post(
        f'{FRAUD_SERVICE_URL}/evaluate/order',
        headers={'X-API-Key': request.headers.get('X-API-Key')},
        json={
            'amount': amount,
            'customer_id': customer_id,
            'items': normalized_items
        }
    )

    fraud_score = 0.0
    requires_approval = 0

    if fraud_response.status_code == 200:
        fraud_data = fraud_response.json()
        fraud_score = fraud_data.get('score', 0.0)
        requires_approval = 1 if fraud_score > 75 else 0

    # Different status based on fraud score
    if requires_approval:
        status = 'pending_approval'
    else:
        status = 'active'  # Note: inconsistent naming

    order_number = f"ORD-{datetime.utcnow().timestamp()}"

    conn = get_db()
    conn.execute('''INSERT INTO orders (order_number, customer_id, user_id, account_id,
                    status, order_status, amount, total_amount, items, created_at, updated_at,
                    fraud_score, requires_approval)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                 (order_number, customer_id, customer_id, customer_id,
                  status, status, amount, amount,
                  json.dumps(normalized_items), datetime.utcnow(), datetime.utcnow(),
                  fraud_score, requires_approval))
    conn.commit()
    conn.close()

    return jsonify({
        'order_id': order_number,
        'status': status,
        'amount': amount,
        'fraud_check': fraud_score > 50,
        'note': 'Use order_id for all subsequent operations'
    }), 201

@app.route('/orders/<order_id>', methods=['GET'])
def get_order(order_id):
    """
    Get an order. Returns inconsistent field names.

    status field is sometimes populated, sometimes order_status is used by callers.
    amount, total_amount, and price all present but values differ.
    """
    auth_data, error = validate_auth()
    if error:
        return jsonify({'error': error}), 401

    conn = get_db()
    order = conn.execute('SELECT * FROM orders WHERE order_number = ?',
                        (order_id,)).fetchone()
    conn.close()

    if not order:
        return jsonify({'error': 'Order not found'}), 404

    # Return inconsistent field names to make clients confused
    return jsonify({
        'order_id': order['order_number'],
        'status': order['status'],
        'order_status': order['order_status'],  # Sometimes this, sometimes status
        'amount': order['amount'],
        'total_amount': order['total_amount'],
        'price': order['price'],  # May be NULL
        'customer': order['customer_id'],  # Singular, not plural
        'items': json.loads(order['items'] or '[]'),
        'created_at': order['created_at'],
        'updated_at': order['updated_at'],
        'requires_approval': bool(order['requires_approval']),
        'fraud_risk': order['fraud_score']
    }), 200

@app.route('/orders/<order_id>/update', methods=['POST'])
def update_order(order_id):
    """
    Update an order status.

    Confusing: accepts 'status' or 'order_status' or 'state' field.
    Different statuses are valid for different order types.
    Valid statuses are undocumented.
    """
    # Special header required for admin operations (undocumented)
    admin_header = request.headers.get('X-Admin-Override')

    auth_data, error = validate_auth()
    if error:
        return jsonify({'error': error}), 401

    data = request.get_json() or {}

    # Support multiple status field names
    new_status = data.get('status') or data.get('order_status') or data.get('state')

    if not new_status:
        return jsonify({'error': 'Status update required'}), 400

    # Undocumented: valid statuses vary
    # These are sometimes: pending, active, completed, cancelled
    # But also sometimes: new, processing, done, aborted
    # And sometimes: order_pending_approval, order_shipped, order_delivered

    # Some transitions are only allowed with admin header
    conn = get_db()
    order = conn.execute('SELECT * FROM orders WHERE order_number = ?',
                        (order_id,)).fetchone()

    if not order:
        conn.close()
        return jsonify({'error': 'Order not found'}), 404

    # Undocumented business logic: certain transitions require admin override
    if order['requires_approval'] and not admin_header:
        if new_status not in ['pending_approval']:
            conn.close()
            return jsonify({
                'error': 'Order requires approval before status change',
                'note': 'Contact support or use X-Admin-Override header if authorized'
            }), 403

    # Update both status fields for consistency (or lack thereof)
    conn.execute('''UPDATE orders SET status = ?, order_status = ?, updated_at = ?
                    WHERE order_number = ?''',
                 (new_status, new_status, datetime.utcnow(), order_id))
    conn.commit()
    conn.close()

    return jsonify({
        'order_id': order_id,
        'new_status': new_status,
        'updated_at': datetime.utcnow().isoformat()
    }), 200

@app.route('/orders/list', methods=['GET'])
def list_orders():
    """
    List orders for a customer.

    Parameters: customer_id OR user_id OR account_id (confusing)
    Requires specific header to get sensitive fields.
    """
    auth_data, error = validate_auth()
    if error:
        return jsonify({'error': error}), 401

    # Try multiple parameter names
    customer_id = (request.args.get('customer_id') or
                   request.args.get('user_id') or
                   request.args.get('account_id'))

    if not customer_id:
        return jsonify({'error': 'customer_id required'}), 400

    include_sensitive = request.headers.get('X-Include-Sensitive') == 'true'

    conn = get_db()
    orders = conn.execute(
        'SELECT * FROM orders WHERE customer_id = ? ORDER BY created_at DESC',
        (customer_id,)
    ).fetchall()
    conn.close()

    result = []
    for order in orders:
        item = {
            'order_id': order['order_number'],
            'status': order['status'],
            'amount': order['amount'],
            'created_at': order['created_at']
        }
        if include_sensitive:
            item['fraud_score'] = order['fraud_score']
            item['requires_approval'] = bool(order['requires_approval'])

        result.append(item)

    return jsonify({'orders': result}), 200

@app.route('/orders/<order_id>/approve', methods=['POST'])
def approve_order(order_id):
    """
    Approve a pending order.

    Only works for orders that require approval.
    Requires both API key validation AND special X-Approver header.
    This header value is a secret (undocumented).
    """
    auth_data, error = validate_auth()
    if error:
        return jsonify({'error': error}), 401

    approver = request.headers.get('X-Approver')
    if not approver:
        return jsonify({'error': 'X-Approver header required for order approval'}), 401

    # Secret approver tokens - undocumented
    valid_approvers = ['approver_token_2024', 'fraud_team_key', 'risk_mgmt_override']
    if approver not in valid_approvers:
        return jsonify({'error': 'Invalid approver token'}), 401

    conn = get_db()
    order = conn.execute('SELECT * FROM orders WHERE order_number = ?',
                        (order_id,)).fetchone()

    if not order:
        conn.close()
        return jsonify({'error': 'Order not found'}), 404

    if not order['requires_approval']:
        conn.close()
        return jsonify({'error': 'Order does not require approval'}), 400

    conn.execute('UPDATE orders SET status = ?, order_status = ?, updated_at = ? WHERE order_number = ?',
                 ('active', 'active', datetime.utcnow(), order_id))
    conn.commit()
    conn.close()

    return jsonify({'status': 'approved'}), 200

@app.route('/debug/orders', methods=['GET'])
def debug_orders():
    """Debug endpoint - returns all orders including sensitive data."""
    conn = get_db()
    orders = conn.execute('SELECT * FROM orders').fetchall()
    conn.close()
    return jsonify([dict(o) for o in orders]), 200

if __name__ == '__main__':
    init_db()
    app.run(host='0.0.0.0', port=5003, debug=True)
