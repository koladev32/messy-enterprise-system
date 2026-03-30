#!/usr/bin/env python3
"""
Integration test script - demonstrates how to work with the messy enterprise platform.

This script shows the common pain points and how to work around them.
"""

import requests
import json
import time
from datetime import datetime

BASE_URL = "http://localhost"
AUTH_SERVICE = f"{BASE_URL}:5001"
ANALYTICS_SERVICE = f"{BASE_URL}:5002"
ORDER_SERVICE = f"{BASE_URL}:5003"
ADMIN_SERVICE = f"{BASE_URL}:5004"
FRAUD_SERVICE = f"{BASE_URL}:5005"

# Global state (should be in a database in real life, but we're demonstrating the platform)
test_user = None
jwt_token = None
api_key = None

def log(message):
    """Log a message with timestamp."""
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {message}")

def section(title):
    """Print a section header."""
    print(f"\n{'='*60}")
    print(f"  {title}")
    print(f"{'='*60}\n")

def create_test_user():
    """Create a test user in the system."""
    global test_user

    section("Creating Test User")

    username = f"testuser_{int(time.time())}"
    email = f"{username}@example.com"
    password = "test_password_123"

    # The admin endpoint requires a special header (undocumented)
    response = requests.post(
        f"{AUTH_SERVICE}/admin/create-user",
        headers={"X-Service-Token": "super-secret-admin-token-that-changes-quarterly"},
        json={
            "username": username,
            "email": email,
            "password": password
        }
    )

    if response.status_code == 201:
        log(f"✓ User created: {username}")
        test_user = {"username": username, "email": email, "password": password}
        return True
    else:
        log(f"✗ Failed to create user: {response.status_code}")
        log(f"  Response: {response.text}")
        return False

def login_and_get_token():
    """Login and get JWT token."""
    global jwt_token

    section("Logging In")

    if not test_user:
        log("✗ No test user created yet")
        return False

    response = requests.post(
        f"{AUTH_SERVICE}/login",
        json={
            "username": test_user["username"],
            "password": test_user["password"]
        }
    )

    if response.status_code == 200:
        data = response.json()
        jwt_token = data["access_token"]
        log(f"✓ Login successful")
        log(f"  JWT Token (first 50 chars): {jwt_token[:50]}...")
        log(f"  Token expires in: {data['expires_in']} seconds")
        log(f"  Note: Response also contains 'x_auth_code' (legacy field): {data.get('x_auth_code')}")
        return True
    else:
        log(f"✗ Login failed: {response.status_code}")
        log(f"  Response: {response.text}")
        return False

def create_api_key():
    """Create an API key for service-to-service communication."""
    global api_key

    section("Creating API Key")

    if not jwt_token:
        log("✗ No JWT token - need to login first")
        return False

    response = requests.post(
        f"{AUTH_SERVICE}/api-keys/create",
        headers={"Authorization": f"Bearer {jwt_token}"},
        json={
            "service_name": "test_service",
            "permissions": ["read", "write"]
        }
    )

    if response.status_code == 201:
        data = response.json()
        api_key = data["api_key"]
        log(f"✓ API key created")
        log(f"  API Key (first 50 chars): {api_key[:50]}...")
        log(f"  ⚠️  CONFUSION: Response has both 'api_key' and 'service_secret' with same value")
        log(f"  ⚠️  Different parts of the system expect different field names")
        log(f"  Expires at: {data['expires_at']}")
        return True
    else:
        log(f"✗ Failed to create API key: {response.status_code}")
        log(f"  Response: {response.text}")
        return False

def test_analytics_event_ingestion():
    """Test sending events to analytics (multiple formats)."""
    section("Testing Analytics Event Ingestion")

    if not api_key:
        log("✗ No API key - need to create one first")
        return False

    # Test 1: Single event with event_type
    log("Test 1: Single event with event_type")
    response = requests.post(
        f"{ANALYTICS_SERVICE}/events/ingest",
        headers={"X-API-Key": api_key},
        json={
            "event_type": "page_view",
            "user_id": test_user["username"],
            "timestamp": int(time.time()),
            "metadata": {"page": "/home"}
        }
    )
    if response.status_code == 200:
        log(f"✓ Event ingested: {response.json()['inserted']} events")
    else:
        log(f"✗ Failed: {response.status_code} - {response.text}")

    # Test 2: Same event but using 'action' instead of 'event_type' (also valid)
    log("\nTest 2: Same event with 'action' field (alternative name)")
    response = requests.post(
        f"{ANALYTICS_SERVICE}/events/ingest",
        headers={"X-API-Key": api_key},
        json={
            "action": "click",  # Different field name, same meaning
            "customer_id": test_user["username"],  # Different field name for user
            "timestamp": int(time.time())
        }
    )
    if response.status_code == 200:
        log(f"✓ Event ingested with alternative field names")
    else:
        log(f"✗ Failed: {response.status_code}")

    # Test 3: Batch of events
    log("\nTest 3: Batch ingestion with multiple formats")
    response = requests.post(
        f"{ANALYTICS_SERVICE}/events/batch",
        headers={"X-API-Key": api_key},
        json={
            "batch_id": f"batch_{int(time.time())}",
            "data": [
                {"event_type": "login", "user_id": test_user["username"]},
                {"action": "purchase", "customer_id": test_user["username"], "amount": 99.99},
                {"event_name": "signup", "uid": test_user["username"]}  # Yet another variant
            ]
        }
    )
    if response.status_code == 202:
        log(f"✓ Batch ingested: {response.json()['events_received']} events")
    else:
        log(f"✗ Failed: {response.status_code}")

def test_order_creation():
    """Test creating an order (which calls fraud service automatically)."""
    section("Testing Order Creation")

    if not api_key:
        log("✗ No API key")
        return False

    # Test 1: Normal order
    log("Test 1: Creating a normal order")
    response = requests.post(
        f"{ORDER_SERVICE}/orders/create",
        headers={"X-API-Key": api_key},
        json={
            "amount": 99.99,
            "customer_id": test_user["username"],
            "items": [
                {"item_id": "item_1", "quantity": 2}
            ]
        }
    )

    if response.status_code == 201:
        order_data = response.json()
        order_id = order_data["order_id"]
        log(f"✓ Order created: {order_id}")
        log(f"  Status: {order_data['status']}")
        log(f"  Fraud check: {order_data['fraud_check']}")

        # Test 2: Get order details (note: different field names in response)
        log("\nTest 2: Getting order details")
        response = requests.get(
            f"{ORDER_SERVICE}/orders/{order_id}",
            headers={"X-API-Key": api_key}
        )

        if response.status_code == 200:
            order_details = response.json()
            log(f"✓ Order retrieved")
            log(f"  ⚠️  CONFUSION: Response has MULTIPLE amount fields:")
            log(f"      - amount: {order_details.get('amount')}")
            log(f"      - total_amount: {order_details.get('total_amount')}")
            log(f"      - price: {order_details.get('price')}")
            log(f"  ⚠️  Also has both 'status' and 'order_status': {order_details.get('status')}")
        else:
            log(f"✗ Failed to get order: {response.status_code}")
    else:
        log(f"✗ Failed to create order: {response.status_code}")
        log(f"  Response: {response.text}")

    # Test 3: High-risk order
    log("\nTest 3: Creating a high-risk order (high amount)")
    response = requests.post(
        f"{ORDER_SERVICE}/orders/create",
        headers={"X-API-Key": api_key},
        json={
            "amount": 15000.00,  # Suspiciously high
            "user_id": test_user["username"],  # Using different field name
            "items": [
                {"sku": "SKU-123", "qty": 1}  # Using different field names
            ]
        }
    )

    if response.status_code == 201:
        order_data = response.json()
        log(f"✓ Order created: {order_data['order_id']}")
        log(f"  Status: {order_data['status']}")
        if order_data["status"] == "pending_approval":
            log(f"  ⚠️  This order requires approval due to fraud score")
            log(f"  Note: Fraud checks are automatic but the score isn't exposed in this response")
    else:
        log(f"✗ Failed: {response.status_code}")

def test_fraud_evaluation():
    """Test the fraud service directly."""
    section("Testing Fraud Service Evaluation")

    if not api_key:
        log("✗ No API key")
        return False

    log("Test 1: Evaluating a normal order")
    response = requests.post(
        f"{FRAUD_SERVICE}/evaluate/order",
        headers={"X-API-Key": api_key},
        json={
            "amount": 50.00,
            "customer_id": test_user["username"],
            "items": [
                {"item_id": "item_1", "quantity": 1}
            ]
        }
    )

    if response.status_code == 200:
        fraud_data = response.json()
        log(f"✓ Fraud evaluation completed")
        log(f"  Score: {fraud_data['score']}")
        log(f"  Risk level: {fraud_data['risk_level']}")
        log(f"  Recommendation: {fraud_data['recommendation']}")
        log(f"  ⚠️  NOTE: Score includes random variance (-2 to +2), so same order gets different scores!")
    else:
        log(f"✗ Failed: {response.status_code}")
        log(f"  Response: {response.text}")
        log(f"  ⚠️  Fraud validation is strict - error messages are vague")

    log("\nTest 2: Invalid request (missing required field)")
    response = requests.post(
        f"{FRAUD_SERVICE}/evaluate/order",
        headers={"X-API-Key": api_key},
        json={
            # Missing customer_id
            "amount": 50.00
        }
    )

    if response.status_code == 400:
        log(f"✗ Evaluation failed (expected)")
        log(f"  Error: {response.json()['error']}")
        log(f"  ⚠️  The error doesn't specify which field is missing - you have to guess")
    else:
        log(f"✗ Expected 400, got {response.status_code}")

def test_admin_operations():
    """Test admin service operations."""
    section("Testing Admin Operations")

    if not api_key:
        log("✗ No API key")
        return False

    log("Test 1: Check service health")
    response = requests.get(
        f"{ADMIN_SERVICE}/health-check/all",
        headers={"X-API-Key": api_key}
    )

    if response.status_code == 200:
        services = response.json()["services"]
        log(f"✓ Health check completed")
        for service_name, status in services.items():
            log(f"  {service_name}: {status['status']}")
    else:
        log(f"✗ Failed: {response.status_code}")

    log("\nTest 2: Get audit logs")
    response = requests.get(
        f"{ADMIN_SERVICE}/audit/logs",
        headers={"X-API-Key": api_key}
    )

    if response.status_code == 200:
        logs = response.json()["logs"]
        log(f"✓ Retrieved {len(logs)} audit logs")
        if len(logs) == 0:
            log(f"  (No logs yet - this might mean you lack permissions)")
    else:
        log(f"✗ Failed: {response.status_code}")

def main():
    """Run all tests."""
    section("Enterprise Platform Integration Test")
    log("This script demonstrates common integration patterns and pain points\n")

    # Step 1: Create user
    if not create_test_user():
        log("\n✗ Cannot continue without user")
        return

    # Step 2: Login
    if not login_and_get_token():
        log("\n✗ Cannot continue without JWT token")
        return

    # Step 3: Create API key
    if not create_api_key():
        log("\n✗ Cannot continue without API key")
        return

    # Step 4: Test each service
    test_analytics_event_ingestion()
    test_order_creation()
    test_fraud_evaluation()
    test_admin_operations()

    # Summary
    section("Summary")
    log("✓ Basic integration test completed\n")
    log("Common pain points demonstrated:")
    log("  1. Multiple field name variants for the same concept")
    log("  2. Inconsistent response structures")
    log("  3. Undocumented special headers and tokens")
    log("  4. Vague error messages")
    log("  5. Non-deterministic fraud scoring")
    log("  6. Hidden inter-service dependencies")
    log("\nSee INTEGRATION_GUIDE.md for more details on working with this system.")

if __name__ == "__main__":
    main()
