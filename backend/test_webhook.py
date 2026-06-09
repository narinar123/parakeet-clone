import requests
import json

def test_mock_webhook_order():
    url = "http://localhost:8000/api/payments/webhook"
    
    # 1. Create a dummy order
    print("Creating mock payment order...")
    res = requests.post("http://localhost:8000/api/payments/create-order", json={
        "user_id": "usr_test_default",
        "amount": 499.0
    })
    order_data = res.json()
    order_link = order_data.get("payment_link")
    print(f"Mock checkout URL: {order_link}")
    
    # Extract order_id from mock checkout URL
    import urllib.parse
    parsed = urllib.parse.urlparse(order_link)
    params = urllib.parse.parse_qs(parsed.query)
    order_id = params.get("order_id", [None])[0]
    
    if not order_id:
        print("Failed to get order_id from checkout link.")
        return

    # 2. Trigger webhook simulation
    payload = {
        "event": "ORDER_PAID",
        "order": {
            "order_id": order_id
        }
    }
    
    headers = {
        "Content-Type": "application/json",
        "x-webhook-signature": "mock_signature" # Handled by fallback check
    }
    
    print(f"Triggering mock payment webhook for Order ID: {order_id}...")
    webhook_res = requests.post(url, data=json.dumps(payload), headers=headers)
    print("Webhook Response:", webhook_res.json())

    # 3. Check updated credits
    user_status = requests.get("http://localhost:8000/api/payments/user-plan/usr_test_default").json()
    print("Updated User Plan Status:", user_status)

if __name__ == "__main__":
    try:
        test_mock_webhook_order()
    except Exception as e:
        print(f"Error during webhook test. Make sure FastAPI server is running on port 8000. Detail: {e}")
