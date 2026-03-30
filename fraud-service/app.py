"""
Fraud Service - Risk evaluation with opaque logic and strict requirements.

Quirks:
- Scoring algorithm is not documented
- Input validation is extremely strict but errors are vague
- Returns different responses based on undocumented thresholds
- Requires specific field names and formats with no error messages explaining why
- Score interpretation varies by service calling it
- Rate limiting exists but is undocumented
"""

from flask import Flask, request, jsonify
import sqlite3
import json
from datetime import datetime, timedelta
import requests
import hashlib
import os

app = Flask(__name__)

DB_PATH = os.getenv('DB_PATH', '/tmp/fraud_service.db')
AUTH_SERVICE_URL = os.getenv('AUTH_SERVICE_URL', 'http://localhost:5001')

# Rate limit tracking (undocumented existence)
RATE_LIMIT_CHECKS = {}

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    # Evaluations log
    c.execute('''CREATE TABLE IF NOT EXISTS evaluations (
        id INTEGER PRIMARY KEY,
        evaluation_type TEXT,
        target_id TEXT,
        user_id TEXT,
        customer_id TEXT,
        score REAL,
        risk_level TEXT,
        factors TEXT,
        raw_response TEXT,
        created_at TIMESTAMP,
        api_key_hash TEXT
    )''')

    # Blocklist - users/orders flagged as fraud
    c.execute('''CREATE TABLE IF NOT EXISTS blocklist (
        id INTEGER PRIMARY KEY,
        blocklist_type TEXT,
        target_id TEXT,
        reason TEXT,
        added_by TEXT,
        added_at TIMESTAMP
    )''')

    # Threshold configuration (poorly documented)
    c.execute('''CREATE TABLE IF NOT EXISTS thresholds (
        id INTEGER PRIMARY KEY,
        threshold_name TEXT UNIQUE,
        value REAL,
        applies_to TEXT,
        updated_at TIMESTAMP
    )''')

    # Initialize default thresholds
    conn.execute('INSERT OR IGNORE INTO thresholds (threshold_name, value, applies_to) VALUES (?, ?, ?)',
                 ('fraud_score_high_risk', 75.0, 'all'))
    conn.execute('INSERT OR IGNORE INTO thresholds (threshold_name, value, applies_to) VALUES (?, ?, ?)',
                 ('fraud_score_review', 50.0, 'all'))

    conn.commit()
    conn.close()

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def validate_auth():
    """Validate API key - returns service name or error."""
    api_key = request.headers.get('X-API-Key')

    if not api_key:
        return None, 'API key required'

    response = requests.post(
        f'{AUTH_SERVICE_URL}/api-keys/validate',
        headers={'X-API-Key': api_key},
        json={}
    )

    if response.status_code != 200:
        return None, 'Invalid API key'

    return response.json().get('service_name'), None

def check_rate_limit(service_name):
    """
    Check rate limit - undocumented limits vary by service.

    Limits (not documented anywhere):
    - auth_service: 100/minute
    - order_api: 50/minute
    - admin_service: 10/minute
    - others: 30/minute
    """
    limits_per_service = {
        'auth_service': 100,
        'order_api': 50,
        'admin_service': 10
    }

    limit = limits_per_service.get(service_name, 30)

    key = f'{service_name}_{datetime.utcnow().minute}'

    RATE_LIMIT_CHECKS[key] = RATE_LIMIT_CHECKS.get(key, 0) + 1

    if RATE_LIMIT_CHECKS[key] > limit:
        return False, f'Rate limit exceeded: {limit} requests per minute'

    return True, None

def calculate_fraud_score(data, service_name):
    """
    Calculate fraud score - algorithm is opaque.

    Input requirements are strict but not documented:
    - amount must be a number
    - customer_id must be provided (or user_id)
    - items must be an array (or sometimes a dict - inconsistent)
    - email must be in specific format
    - timestamp must be recent (within 24 hours)

    Score is 0-100:
    - 0-30: Low risk
    - 30-75: Review recommended
    - 75+: High risk / block

    But the thresholds actually vary depending on undocumented factors.
    """
    score = 0.0

    # Amount check (strict format required)
    if 'amount' not in data:
        return None, 'amount field required'

    try:
        amount = float(data['amount'])
    except (ValueError, TypeError):
        return None, 'amount must be a number'

    # Customer ID check
    customer_id = data.get('customer_id') or data.get('user_id')
    if not customer_id:
        return None, 'customer_id or user_id required'

    # Items validation (format varies)
    items = data.get('items', [])
    if isinstance(items, dict):
        items = [items]

    # Check if amount is suspiciously round (heuristic)
    if amount == int(amount) and amount % 100 == 0:
        score += 5.0

    # Check if amount is very high (heuristic)
    if amount > 10000:
        score += 15.0
    elif amount > 5000:
        score += 8.0

    # Items check (strict)
    if not items:
        score += 10.0  # Suspicious to have order with no items
    else:
        # Check if items have required fields (inconsistently enforced)
        for item in items:
            if 'item_id' not in item and 'sku' not in item:
                return None, 'Each item must have item_id or sku'
            if 'quantity' not in item and 'qty' not in item:
                return None, 'Each item must have quantity or qty'

        # Check suspicious quantities
        qty_sum = sum(i.get('quantity', i.get('qty', 0)) for i in items)
        if qty_sum > 100:
            score += 20.0

    # Email check (if provided, format is strict)
    email = data.get('email')
    if email:
        if '@' not in email or '.' not in email.split('@')[1]:
            return None, 'Invalid email format'
        # Suspicious domains add points
        domain = email.split('@')[1].lower()
        if domain in ['test.com', 'example.com', 'temp-email.com']:
            score += 30.0

    # Timestamp check (if provided)
    timestamp = data.get('timestamp')
    if timestamp:
        try:
            if isinstance(timestamp, (int, float)):
                order_time = datetime.fromtimestamp(timestamp)
            else:
                order_time = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))

            age_hours = (datetime.utcnow() - order_time).total_seconds() / 3600

            if age_hours < 0:
                score += 40.0  # Future timestamp = suspicious
            elif age_hours > 24:
                score += 5.0  # Old timestamp = slightly suspicious
        except:
            return None, 'Invalid timestamp format'

    # Customer history check (based on evaluations in DB)
    conn = get_db()
    recent_evals = conn.execute(
        '''SELECT AVG(score) as avg_score, COUNT(*) as count
           FROM evaluations
           WHERE customer_id = ? AND created_at > ?''',
        (customer_id, datetime.utcnow() - timedelta(days=30))
    ).fetchone()
    conn.close()

    if recent_evals and recent_evals['count'] and recent_evals['count'] > 5:
        avg_score = recent_evals['avg_score']
        if avg_score > 60:
            score += 20.0  # Pattern of high-risk orders

    # Service-specific adjustments (undocumented)
    if service_name == 'admin_service':
        score *= 0.8  # Admin service orders get lower scores
    elif service_name == 'order_api':
        score *= 1.0  # No adjustment

    # Random factor (undocumented - makes scoring non-deterministic)
    import random
    score += random.uniform(-2, 2)

    return min(100.0, max(0.0, score)), None

@app.route('/health', methods=['GET'])
def health():
    return jsonify({'status': 'ok'})

@app.route('/evaluate/order', methods=['POST'])
def evaluate_order():
    """
    Evaluate an order for fraud risk.

    Input fields required (strict validation):
    - amount: number
    - customer_id or user_id
    - items: array of {item_id/sku, quantity/qty}

    Returns: {score, risk_level, recommendation}

    But recommendation meanings are undocumented.
    """
    service_name, error = validate_auth()
    if error:
        return jsonify({'error': error}), 401

    allowed, limit_error = check_rate_limit(service_name)
    if not allowed:
        return jsonify({'error': limit_error}), 429

    data = request.get_json() or {}

    score, error = calculate_fraud_score(data, service_name)

    if error:
        # Error messages are vague - clients have to guess
        return jsonify({'error': error, 'code': 'FRAUD_VALIDATION_FAILED'}), 400

    # Determine risk level (thresholds are stored but accessed inconsistently)
    if score > 75:
        risk_level = 'high'
        recommendation = 'block'
    elif score > 50:
        risk_level = 'medium'
        recommendation = 'review'
    else:
        risk_level = 'low'
        recommendation = 'allow'

    # Log the evaluation
    conn = get_db()
    conn.execute('''INSERT INTO evaluations (evaluation_type, customer_id, score, risk_level,
                    factors, created_at, api_key_hash)
                    VALUES (?, ?, ?, ?, ?, ?, ?)''',
                 ('order', data.get('customer_id') or data.get('user_id'),
                  score, risk_level,
                  json.dumps({'amount': data.get('amount')}),
                  datetime.utcnow(), hashlib.md5('key'.encode()).hexdigest()))
    conn.commit()
    conn.close()

    # Check if customer is on blocklist
    customer_id = data.get('customer_id') or data.get('user_id')
    conn = get_db()
    blocklisted = conn.execute(
        'SELECT * FROM blocklist WHERE blocklist_type = ? AND target_id = ?',
        ('customer', customer_id)
    ).fetchone()
    conn.close()

    if blocklisted:
        return jsonify({
            'score': 100.0,
            'risk_level': 'critical',
            'recommendation': 'block',
            'reason': 'Customer blocklisted',
            'note': 'This score overrides normal evaluation'
        }), 200

    return jsonify({
        'score': round(score, 2),
        'risk_level': risk_level,
        'recommendation': recommendation,
        'note': 'Score is for internal use only - do not expose to customers'
    }), 200

@app.route('/evaluate/user', methods=['POST'])
def evaluate_user():
    """
    Evaluate a user for fraud risk - different from order evaluation.

    Even more strict input validation:
    - user_id or email required (but behavior differs)
    - account_age_days optional but changes scoring
    - interaction_count optional
    """
    service_name, error = validate_auth()
    if error:
        return jsonify({'error': error}), 401

    allowed, limit_error = check_rate_limit(service_name)
    if not allowed:
        return jsonify({'error': limit_error}), 429

    data = request.get_json() or {}

    user_id = data.get('user_id') or data.get('email')
    if not user_id:
        return jsonify({'error': 'user_id or email required'}), 400

    score = 0.0

    # Account age scoring
    account_age = data.get('account_age_days')
    if account_age:
        if account_age < 1:
            score += 30.0  # Brand new account = suspicious
        elif account_age < 7:
            score += 15.0
        elif account_age < 30:
            score += 5.0

    # Interaction count
    interaction_count = data.get('interaction_count', 0)
    if interaction_count == 0:
        score += 20.0  # No prior interactions = suspicious
    elif interaction_count < 5:
        score += 10.0

    # Check history
    conn = get_db()
    recent_evals = conn.execute(
        '''SELECT AVG(score) as avg_score
           FROM evaluations
           WHERE (target_id = ? OR customer_id = ?) AND evaluation_type = ? AND created_at > ?''',
        (user_id, user_id, 'user', datetime.utcnow() - timedelta(days=30))
    ).fetchone()
    conn.close()

    if recent_evals and recent_evals['avg_score']:
        if recent_evals['avg_score'] > 60:
            score += 25.0

    risk_level = 'high' if score > 75 else ('medium' if score > 50 else 'low')

    return jsonify({
        'score': round(score, 2),
        'risk_level': risk_level,
        'recommendation': 'block' if score > 75 else ('review' if score > 50 else 'allow')
    }), 200

@app.route('/blocklist/add', methods=['POST'])
def add_to_blocklist():
    """
    Add customer or order to blocklist.

    Requires special header (undocumented).
    """
    blocklist_token = request.headers.get('X-Blocklist-Token')

    # Hardcoded token
    if blocklist_token != 'blocklist_mgmt_key_2024':
        return jsonify({'error': 'Unauthorized'}), 401

    data = request.get_json() or {}
    blocklist_type = data.get('type')  # 'customer' or 'order'
    target_id = data.get('target_id')
    reason = data.get('reason')

    if not blocklist_type or not target_id:
        return jsonify({'error': 'type and target_id required'}), 400

    conn = get_db()
    conn.execute('''INSERT INTO blocklist (blocklist_type, target_id, reason, added_by, added_at)
                    VALUES (?, ?, ?, ?, ?)''',
                 (blocklist_type, target_id, reason, 'admin', datetime.utcnow()))
    conn.commit()
    conn.close()

    return jsonify({'status': 'added'}), 201

@app.route('/debug/scores', methods=['GET'])
def debug_scores():
    """Debug endpoint - returns all evaluations."""
    conn = get_db()
    evals = conn.execute('SELECT * FROM evaluations ORDER BY created_at DESC LIMIT 100').fetchall()
    conn.close()
    return jsonify([dict(e) for e in evals]), 200

if __name__ == '__main__':
    init_db()
    app.run(host='0.0.0.0', port=5005, debug=True)
