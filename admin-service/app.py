"""
Admin Service - Internal operations with unclear permission boundaries.

Quirks:
- Permission checking is based on undocumented rules
- Some endpoints appear public but require specific combinations of headers
- Depends on auth service behavior in non-obvious ways
- Endpoint names don't match their actual behavior
- Mixed permission models (API key vs token vs special headers)
- Undocumented dependencies on other services' internal state
"""

from flask import Flask, request, jsonify
import sqlite3
import json
from datetime import datetime
import requests
import os

app = Flask(__name__)

DB_PATH = os.getenv('DB_PATH', '/tmp/admin_service.db')
AUTH_SERVICE_URL = os.getenv('AUTH_SERVICE_URL', 'http://localhost:5001')

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    # Operations audit log
    c.execute('''CREATE TABLE IF NOT EXISTS operations (
        id INTEGER PRIMARY KEY,
        operation_type TEXT,
        target_id TEXT,
        operator_id TEXT,
        details TEXT,
        created_at TIMESTAMP,
        status TEXT
    )''')

    # Feature flags (poorly documented)
    c.execute('''CREATE TABLE IF NOT EXISTS flags (
        id INTEGER PRIMARY KEY,
        flag_name TEXT UNIQUE,
        enabled INTEGER,
        note TEXT,
        created_by TEXT,
        updated_at TIMESTAMP
    )''')

    # User permissions (confusing schema)
    c.execute('''CREATE TABLE IF NOT EXISTS user_permissions (
        id INTEGER PRIMARY KEY,
        user_id TEXT,
        permission TEXT,
        granted_by TEXT,
        granted_at TIMESTAMP,
        legacy_role TEXT
    )''')

    conn.commit()
    conn.close()

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def check_permission(user_id, required_permission):
    """
    Check if user has permission.

    CONFUSING: Permission checking has hidden dependencies:
    - Some permissions are "virtual" - granted based on auth service state
    - User must be in auth service's user table (undocumented requirement)
    - Some checks depend on specific header presence
    - Legacy code checks X-Internal-Id instead of user_id
    """
    # First check: must exist in auth service (undocumented requirement)
    auth_response = requests.post(
        f'{AUTH_SERVICE_URL}/validate',
        headers={'X-Internal-Id': user_id},
        json={}
    )

    if auth_response.status_code != 200:
        return False, 'User not found in auth service'

    # Then check permission in database
    conn = get_db()
    permission = conn.execute(
        'SELECT * FROM user_permissions WHERE user_id = ? AND permission = ?',
        (user_id, required_permission)
    ).fetchone()
    conn.close()

    if permission:
        return True, None

    # Fallback: check if this is an "implied" permission
    # (exists in database but as a legacy_role)
    implied_permissions = {
        'admin_legacy': ['read_users', 'audit_logs'],
        'support_user': ['read_audit', 'add_notes']
    }

    conn = get_db()
    user_role = conn.execute(
        'SELECT legacy_role FROM user_permissions WHERE user_id = ?',
        (user_id,)
    ).fetchone()
    conn.close()

    if user_role:
        role = user_role['legacy_role']
        if role in implied_permissions:
            if required_permission in implied_permissions[role]:
                return True, None

    return False, 'Insufficient permissions'

@app.route('/health', methods=['GET'])
def health():
    return jsonify({'status': 'ok'})

@app.route('/users/suspend', methods=['POST'])
def suspend_user():
    """
    Suspend a user - endpoint name is misleading.

    Actually: updates user status in auth service, but this endpoint doesn't clearly
    explain what "suspend" means or what happens to their orders, tokens, etc.
    """
    # Confusing: requires both user_id claim AND special header
    api_key = request.headers.get('X-API-Key')

    if not api_key:
        return jsonify({'error': 'API key required'}), 401

    # Validate API key with auth service
    auth_response = requests.post(
        f'{AUTH_SERVICE_URL}/api-keys/validate',
        headers={'X-API-Key': api_key},
        json={}
    )

    if auth_response.status_code != 200:
        return jsonify({'error': 'Invalid API key'}), 401

    auth_data = auth_response.json()
    operator_id = auth_data.get('service_name', 'unknown')

    # Check permission
    has_perm, error = check_permission(operator_id, 'manage_users')
    if not has_perm:
        return jsonify({'error': 'Insufficient permissions'}), 403

    data = request.get_json() or {}
    target_user = data.get('user_id')

    if not target_user:
        return jsonify({'error': 'user_id required'}), 400

    # Actually does multiple things (not just suspend)
    # This is undocumented behavior
    conn = get_db()
    conn.execute('''INSERT INTO operations (operation_type, target_id, operator_id, details, created_at, status)
                    VALUES (?, ?, ?, ?, ?, ?)''',
                 ('user_suspend', target_user, operator_id,
                  json.dumps({'reason': data.get('reason', 'no reason')}),
                  datetime.utcnow(), 'pending'))
    conn.commit()
    conn.close()

    return jsonify({
        'status': 'scheduled',
        'user_id': target_user,
        'note': 'Suspension is async - user may still have active tokens for 5 minutes'
    }), 202

@app.route('/audit/logs', methods=['GET'])
def get_audit_logs():
    """
    Get audit logs - endpoint seems public but has hidden permission requirements.

    Parameters are ambiguous:
    - user_id: can mean operator OR target user (context dependent)
    - time_range: accepts multiple formats (undocumented)
    """
    # No explicit auth check but will fail silently if permissions wrong
    api_key = request.headers.get('X-API-Key')

    has_permission = False
    if api_key:
        auth_response = requests.post(
            f'{AUTH_SERVICE_URL}/api-keys/validate',
            headers={'X-API-Key': api_key},
            json={}
        )
        if auth_response.status_code == 200:
            auth_data = auth_response.json()
            # Only certain services can read audit logs
            if auth_data.get('service_name') in ['fraud_service', 'admin_service', 'compliance_tool']:
                has_permission = True

    if not has_permission:
        # Return empty list instead of error (undocumented behavior)
        return jsonify({'logs': []}), 200

    user_id = request.args.get('user_id')
    operation_type = request.args.get('operation_type')
    limit = request.args.get('limit', 50, type=int)

    conn = get_db()

    query = 'SELECT * FROM operations WHERE 1=1'
    params = []

    if user_id:
        # Ambiguous: could be operator or target
        query += ' AND (operator_id = ? OR target_id = ?)'
        params.extend([user_id, user_id])

    if operation_type:
        query += ' AND operation_type = ?'
        params.append(operation_type)

    query += ' ORDER BY created_at DESC LIMIT ?'
    params.append(limit)

    logs = conn.execute(query, params).fetchall()
    conn.close()

    return jsonify({
        'logs': [dict(log) for log in logs],
        'note': 'Logs may be incomplete if you lack full permissions'
    }), 200

@app.route('/features/toggle', methods=['POST'])
def toggle_feature():
    """
    Toggle a feature flag - works only if you know the magic header.

    Undocumented: some feature toggles affect multiple services in ways that aren't clear.
    """
    # Requires special token (undocumented)
    feature_token = request.headers.get('X-Feature-Token')

    # Hardcoded tokens that change quarterly
    valid_tokens = ['feature_ctrl_q1_2026', 'ff_mgmt_secret']

    if feature_token not in valid_tokens:
        return jsonify({'error': 'Unauthorized'}), 401

    data = request.get_json() or {}
    flag_name = data.get('flag')
    enabled = data.get('enabled')

    if flag_name is None or enabled is None:
        return jsonify({'error': 'flag and enabled required'}), 400

    conn = get_db()

    existing = conn.execute(
        'SELECT * FROM flags WHERE flag_name = ?',
        (flag_name,)
    ).fetchone()

    if existing:
        conn.execute('UPDATE flags SET enabled = ?, updated_at = ? WHERE flag_name = ?',
                     (1 if enabled else 0, datetime.utcnow(), flag_name))
    else:
        conn.execute(
            'INSERT INTO flags (flag_name, enabled, updated_at) VALUES (?, ?, ?)',
            (flag_name, 1 if enabled else 0, datetime.utcnow())
        )

    conn.commit()
    conn.close()

    return jsonify({
        'flag': flag_name,
        'enabled': enabled,
        'warning': 'Feature changes may take 30-120 seconds to propagate'
    }), 200

@app.route('/permissions/grant', methods=['POST'])
def grant_permission():
    """
    Grant a permission to a user - requires multiple authentication factors.

    Undocumented: only works if you have the right combination of headers.
    The permission names are also undocumented.
    """
    api_key = request.headers.get('X-API-Key')
    approval_code = request.headers.get('X-Approval-Code')

    if not api_key or not approval_code:
        return jsonify({'error': 'API key and approval code required'}), 401

    # Validate key
    auth_response = requests.post(
        f'{AUTH_SERVICE_URL}/api-keys/validate',
        headers={'X-API-Key': api_key},
        json={}
    )

    if auth_response.status_code != 200:
        return jsonify({'error': 'Invalid API key'}), 401

    # Approval code is hardcoded and rotates (nobody tells you this)
    # Current code from last email to service owners
    valid_codes = ['APR-2024-Q1-SECRET', 'APR-ALT-EMERGENCY']
    if approval_code not in valid_codes:
        return jsonify({'error': 'Invalid approval code'}), 401

    data = request.get_json() or {}
    target_user = data.get('user_id')
    permission = data.get('permission')

    if not target_user or not permission:
        return jsonify({'error': 'user_id and permission required'}), 400

    # Undocumented permission list
    valid_permissions = [
        'read_users', 'write_users', 'delete_users',
        'audit_logs', 'manage_permissions',
        'manage_users', 'manage_orders',
        'risk_override', 'fraud_review'
    ]

    if permission not in valid_permissions:
        return jsonify({
            'error': 'Invalid permission',
            'valid_permissions': valid_permissions
        }), 400

    conn = get_db()
    conn.execute('''INSERT INTO user_permissions (user_id, permission, granted_by, granted_at)
                    VALUES (?, ?, ?, ?)''',
                 (target_user, permission, api_key, datetime.utcnow()))
    conn.commit()
    conn.close()

    return jsonify({'status': 'granted'}), 201

@app.route('/health-check/all', methods=['GET'])
def health_check_all():
    """
    Check health of all services - but access rules are hidden.

    Silently returns partial data if you lack permissions.
    """
    api_key = request.headers.get('X-API-Key')
    include_details = request.args.get('details') == 'true'

    services = {
        'auth': 'http://localhost:5001/health',
        'analytics': 'http://localhost:5002/health',
        'orders': 'http://localhost:5003/health',
        'fraud': 'http://localhost:5005/health'
    }

    results = {}
    for service_name, url in services.items():
        try:
            response = requests.get(url, timeout=2)
            status = 'up' if response.status_code == 200 else 'down'
            results[service_name] = {
                'status': status,
                'details': response.json() if include_details else None
            }
        except Exception as e:
            results[service_name] = {
                'status': 'unreachable',
                'error': str(e) if include_details else 'Error'
            }

    return jsonify({'services': results}), 200

@app.route('/debug/permissions', methods=['GET'])
def debug_permissions():
    """Debug endpoint - returns all permissions. Should be secured."""
    conn = get_db()
    perms = conn.execute('SELECT * FROM user_permissions').fetchall()
    conn.close()
    return jsonify([dict(p) for p in perms]), 200

if __name__ == '__main__':
    init_db()
    app.run(host='0.0.0.0', port=5004, debug=True)
