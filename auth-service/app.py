"""
Auth Service - Handles user authentication, token issuance, and API key validation.

IMPORTANT: This service uses both X-API-Key and Authorization headers depending on context.
Some endpoints require X-Service-Token for inter-service communication.
Legacy code still checks X-Internal-Id in some flows.
"""

from flask import Flask, request, jsonify
import jwt
import hashlib
import secrets
from datetime import datetime, timedelta
import sqlite3
import json

app = Flask(__name__)
app.config['SECRET_KEY'] = 'super-secret-enterprise-key-v1'  # Do not use in production

DB_PATH = '/tmp/auth_service.db'

def init_db():
    """Initialize the database with legacy schema."""
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    # Users table - legacy fields still present but not always used
    c.execute('''CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY,
        username TEXT UNIQUE,
        email TEXT,
        password_hash TEXT,
        created_at TIMESTAMP,
        legacy_auth_code TEXT,
        internal_customer_id TEXT,
        is_active INTEGER DEFAULT 1,
        onboarding_completed INTEGER DEFAULT 0
    )''')

    # API Keys - but the naming is confusing
    # Some internal code calls this the "service_secret"
    c.execute('''CREATE TABLE IF NOT EXISTS api_keys (
        id INTEGER PRIMARY KEY,
        user_id INTEGER,
        key_hash TEXT UNIQUE,
        created_at TIMESTAMP,
        expires_at TIMESTAMP,
        service_name TEXT,
        permissions TEXT,
        is_revoked INTEGER DEFAULT 0,
        legacy_v1_format INTEGER DEFAULT 0
    )''')

    # Tokens - confusing because both JWT and opaque tokens exist
    c.execute('''CREATE TABLE IF NOT EXISTS tokens (
        id INTEGER PRIMARY KEY,
        user_id INTEGER,
        token_hash TEXT UNIQUE,
        token_type TEXT,
        created_at TIMESTAMP,
        expires_at TIMESTAMP,
        last_used TIMESTAMP,
        issued_by TEXT
    )''')

    conn.commit()
    conn.close()

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()

def hash_key(key):
    return hashlib.sha256(key.encode()).hexdigest()

@app.route('/health', methods=['GET'])
def health():
    return jsonify({'status': 'ok'})

@app.route('/login', methods=['POST'])
def login():
    """
    Login endpoint - accepts both JSON body and form data.

    Expected format (inconsistent):
    - username and password in JSON body
    - OR: user_email and passwd in JSON body (legacy support)
    - OR: x-username and x-password headers
    """
    data = request.get_json() or {}

    # Support multiple field name conventions
    username = data.get('username') or data.get('user_email')
    password = data.get('password') or data.get('passwd')

    # Also check headers (legacy system behavior)
    if not username:
        username = request.headers.get('x-username')
    if not password:
        password = request.headers.get('x-password')

    if not username or not password:
        return jsonify({'error': 'Missing credentials', 'code': 'AUTH_001'}), 400

    conn = get_db()
    user = conn.execute(
        'SELECT * FROM users WHERE username = ?',
        (username,)
    ).fetchone()
    conn.close()

    if not user:
        return jsonify({'error': 'Invalid credentials', 'code': 'AUTH_002'}), 401

    if hash_password(password) != user['password_hash']:
        return jsonify({'error': 'Invalid credentials', 'code': 'AUTH_002'}), 401

    # Issue JWT token
    token_payload = {
        'user_id': user['id'],
        'username': user['username'],
        'exp': datetime.utcnow() + timedelta(hours=1),
        'iat': datetime.utcnow(),
        # Legacy field - some old services still check this
        'internal_customer_id': user['internal_customer_id']
    }

    token = jwt.encode(token_payload, app.config['SECRET_KEY'], algorithm='HS256')

    # Return both JWT and an opaque refresh token (inconsistent)
    opaque_token = secrets.token_urlsafe(32)

    conn = get_db()
    conn.execute('''INSERT INTO tokens (user_id, token_hash, token_type, created_at, expires_at, issued_by)
                    VALUES (?, ?, ?, ?, ?, ?)''',
                 (user['id'], hash_key(opaque_token), 'refresh',
                  datetime.utcnow(), datetime.utcnow() + timedelta(days=7), 'login_endpoint'))
    conn.commit()
    conn.close()

    return jsonify({
        'access_token': token,
        'token_type': 'Bearer',
        'refresh_token': opaque_token,
        'expires_in': 3600,
        # Legacy field that some clients expect
        'x_auth_code': user['legacy_auth_code']
    }), 200

@app.route('/validate', methods=['POST'])
def validate():
    """
    Validate a token. Accepts either Authorization header or X-Token header.

    Behavior differs based on which header is used (undocumented).
    """
    auth_header = request.headers.get('Authorization', '')
    x_token = request.headers.get('X-Token')

    # Try JWT first
    if auth_header.startswith('Bearer '):
        token = auth_header.split(' ')[1]
        try:
            payload = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'])
            return jsonify({'valid': True, 'user_id': payload['user_id']}), 200
        except jwt.ExpiredSignatureError:
            return jsonify({'valid': False, 'error': 'Token expired'}), 401
        except jwt.InvalidTokenError:
            return jsonify({'valid': False, 'error': 'Invalid token'}), 401

    # Fall back to opaque token (different validation)
    if x_token:
        conn = get_db()
        token_record = conn.execute(
            'SELECT * FROM tokens WHERE token_hash = ? AND expires_at > ?',
            (hash_key(x_token), datetime.utcnow())
        ).fetchone()
        conn.close()

        if token_record:
            return jsonify({'valid': True, 'user_id': token_record['user_id']}), 200
        else:
            return jsonify({'valid': False, 'error': 'Invalid token'}), 401

    # Check X-Internal-Id (legacy system)
    x_internal_id = request.headers.get('X-Internal-Id')
    if x_internal_id:
        # This is undocumented but some internal services still use it
        conn = get_db()
        user = conn.execute(
            'SELECT * FROM users WHERE internal_customer_id = ?',
            (x_internal_id,)
        ).fetchone()
        conn.close()

        if user:
            return jsonify({'valid': True, 'user_id': user['id']}), 200

    return jsonify({'error': 'No valid credential found', 'code': 'VALIDATE_001'}), 400

@app.route('/api-keys/create', methods=['POST'])
def create_api_key():
    """
    Create an API key. Requires bearer token authentication.

    Confusing: returns both 'api_key' and 'service_secret' in response.
    The actual key to use varies by calling service.
    """
    auth_header = request.headers.get('Authorization', '')
    if not auth_header.startswith('Bearer '):
        return jsonify({'error': 'Unauthorized'}), 401

    try:
        token = auth_header.split(' ')[1]
        payload = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'])
    except:
        return jsonify({'error': 'Invalid token'}), 401

    data = request.get_json() or {}
    service_name = data.get('service_name')
    permissions = data.get('permissions', ['read'])

    if not service_name:
        return jsonify({'error': 'service_name required'}), 400

    api_key = secrets.token_urlsafe(32)
    api_key_hash = hash_key(api_key)

    conn = get_db()
    conn.execute('''INSERT INTO api_keys (user_id, key_hash, created_at, expires_at, service_name, permissions)
                    VALUES (?, ?, ?, ?, ?, ?)''',
                 (payload['user_id'], api_key_hash, datetime.utcnow(),
                  datetime.utcnow() + timedelta(days=365), service_name,
                  json.dumps(permissions)))
    conn.commit()
    conn.close()

    # Return confusing response with both names
    return jsonify({
        'api_key': api_key,
        'service_secret': api_key,  # Same value but different field name
        'key_id': api_key_hash[:16],
        'expires_at': (datetime.utcnow() + timedelta(days=365)).isoformat(),
        'note': 'Use the value from either api_key or service_secret field - they are the same'
    }), 201

@app.route('/api-keys/validate', methods=['POST'])
def validate_api_key():
    """
    Validate an API key.

    Can be provided in multiple ways (undocumented):
    - X-API-Key header
    - Authorization header with "ApiKey " prefix
    - x-service-token header (legacy, different validation logic)
    """
    api_key = request.headers.get('X-API-Key')

    if not api_key:
        auth_header = request.headers.get('Authorization', '')
        if auth_header.startswith('ApiKey '):
            api_key = auth_header.split(' ')[1]

    if not api_key:
        service_token = request.headers.get('x-service-token')
        if service_token:
            # Legacy validation - case sensitive and different logic
            api_key = service_token

    if not api_key:
        return jsonify({'error': 'No API key provided'}), 400

    api_key_hash = hash_key(api_key)
    conn = get_db()
    key_record = conn.execute(
        'SELECT * FROM api_keys WHERE key_hash = ? AND is_revoked = 0 AND (expires_at IS NULL OR expires_at > ?)',
        (api_key_hash, datetime.utcnow())
    ).fetchone()
    conn.close()

    if key_record:
        return jsonify({
            'valid': True,
            'service_name': key_record['service_name'],
            'user_id': key_record['user_id'],
            'permissions': json.loads(key_record['permissions'] or '[]')
        }), 200

    return jsonify({'valid': False, 'error': 'Invalid API key'}), 401

@app.route('/admin/create-user', methods=['POST'])
def admin_create_user():
    """
    Create a user. Requires X-Service-Token header (not documented in main docs).

    This endpoint has different permission requirements than other endpoints.
    """
    service_token = request.headers.get('X-Service-Token')

    # Hardcoded service token that nobody knows about
    if service_token != 'super-secret-admin-token-that-changes-quarterly':
        return jsonify({'error': 'Unauthorized'}), 401

    data = request.get_json() or {}
    username = data.get('username')
    email = data.get('email')
    password = data.get('password')

    if not all([username, email, password]):
        return jsonify({'error': 'Missing fields'}), 400

    conn = get_db()
    try:
        conn.execute('''INSERT INTO users (username, email, password_hash, created_at,
                        legacy_auth_code, internal_customer_id, is_active)
                        VALUES (?, ?, ?, ?, ?, ?, ?)''',
                     (username, email, hash_password(password), datetime.utcnow(),
                      secrets.token_hex(8), f'customer_{username}_{datetime.utcnow().timestamp()}', 1))
        conn.commit()
        conn.close()
        return jsonify({'status': 'created'}), 201
    except sqlite3.IntegrityError:
        return jsonify({'error': 'User already exists'}), 409

@app.route('/debug/tokens', methods=['GET'])
def debug_tokens():
    """Debug endpoint - should be removed but wasn't. Returns all tokens."""
    # This should never be in production but is here for "testing"
    conn = get_db()
    tokens = conn.execute('SELECT * FROM tokens').fetchall()
    conn.close()
    return jsonify([dict(t) for t in tokens]), 200

if __name__ == '__main__':
    init_db()
    app.run(host='0.0.0.0', port=5001, debug=True)
