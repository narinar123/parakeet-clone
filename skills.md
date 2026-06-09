# UPI Autopay and Cashfree Integration Guide

This document acts as a persistent memory and reference manual for integrating **Cashfree Payments** and **UPI Autopay Mandates** into the copilot platform.

---

## 1. Cashfree API Authentication

Cashfree requires two headers for authenticating server-side REST API calls:
- `x-client-id`: Your Cashfree App ID.
- `x-client-secret`: Your Cashfree API Secret Key.
- `x-api-version`: Set to `2023-08-01` (latest stable version).

For sandbox testing, use the endpoint: `https://sandbox.cashfree.com/pg`
For production, use the endpoint: `https://api.cashfree.com/pg`

---

## 2. Webhook Signature Verification

Cashfree sends POST requests to your registered webhook URL. To verify the payload authenticity, you must compute the signature on the raw request body and compare it with the `x-webhook-signature` header.

### Verification Algorithm (Python)

```python
import hmac
import hashlib
import base64

def verify_cashfree_signature(raw_payload: bytes, signature_header: str, secret_key: str) -> bool:
    """
    Verifies Cashfree webhook signature using HMAC-SHA256.
    """
    computed_signature = hmac.new(
        secret_key.encode('utf-8'),
        raw_payload,
        hashlib.sha256
    ).digest()
    
    encoded_signature = base64.b64encode(computed_signature).decode('utf-8')
    return hmac.compare_digest(encoded_signature, signature_header)
```

---

## 3. UPI Autopay & Mandates Flow

UPI Autopay enables automatic recurring billing (subscriptions) using a one-time UPI validation.

### Step 1: Create a Subscription Plan
Define the billing model (weekly, monthly, custom).
- **API Endpoint**: `POST /plans`
- **Request Body**:
  ```json
  {
    "plan_id": "copilot_monthly_pro",
    "plan_name": "Copilot Pro Monthly Plan",
    "type": "PERIODIC",
    "interval_type": "MONTH",
    "intervals": 1,
    "amount": 2999
  }
  ```

### Step 2: Create a Subscription Mandate
Request the user to authorize the UPI mandate.
- **API Endpoint**: `POST /subscriptions`
- **Request Body**:
  ```json
  {
    "subscription_id": "sub_usr_8923",
    "plan_id": "copilot_monthly_pro",
    "customer_name": "Jane Doe",
    "customer_email": "jane@example.com",
    "customer_phone": "9876543210",
    "auth_type": "UPI"
  }
  ```
- **Response**: Returns a `payment_link`. When the user opens it in their UPI app, they complete a Rs. 1 authorization transaction to register the autopay mandate.

### Step 3: Webhook Notification
Once authorized, Cashfree triggers a webhook notification:
- **Event**: `SUBSCRIPTION_ACTIVATED`
- **Payload**: Contains the `subscription_id`, `mandate_details`, and user identification.

### Step 4: Recurring Billing Trigger
To charge subsequent intervals:
- **API Endpoint**: `POST /subscriptions/{subscription_id}/charge`
- **Request Body**:
  ```json
  {
    "charge_id": "charge_usr_8923_m2",
    "amount": 2999
  }
  ```
  *(UPI will execute the pre-authorized mandate automatically without requiring user OTP/pin intervention)*
