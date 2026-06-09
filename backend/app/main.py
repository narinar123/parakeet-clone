import logging
import json
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, UploadFile, File, Form, HTTPException, Depends, Request
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from app.config import settings
from app.services.websocket_manager import manager
from app.services.rag_service import rag_service
from app.services.payment_service import payment_service
from app.db import init_db, get_db, User, UserSubscription, Transaction

# Configure logger
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("main")

# Initialize database tables
init_db()

app = FastAPI(title=settings.PROJECT_NAME)

# Setup CORS for Tauri development and production
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/api/health")
async def health_check():
    qdrant_status = "healthy"
    try:
        rag_service.qdrant_client.get_collections()
    except Exception as e:
        logger.error(f"Health check Qdrant failure: {e}")
        qdrant_status = f"unhealthy: {e}"
        
    return {
        "status": "healthy",
        "project": settings.PROJECT_NAME,
        "qdrant_status": qdrant_status,
        "openai_key_configured": bool(settings.OPENAI_API_KEY),
        "anthropic_key_configured": bool(settings.ANTHROPIC_API_KEY),
        "cashfree_configured": settings.CASHFREE_SECRET_KEY != "cf_secret_key_placeholder"
    }

@app.post("/api/ingest-resume")
async def ingest_resume(file: UploadFile = File(...)):
    if not file.filename.endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")
    
    try:
        file_bytes = await file.read()
        extracted_text = rag_service.extract_text_from_pdf(file_bytes)
        if not extracted_text.strip():
            raise HTTPException(status_code=400, detail="The PDF appears to be empty or contains un-extractable text.")
        
        chunks_count = rag_service.ingest_document(extracted_text, doc_name=file.filename)
        return {
            "status": "success",
            "message": f"Successfully parsed and stored {chunks_count} chunks from {file.filename}.",
            "filename": file.filename,
            "chunks": chunks_count
        }
    except Exception as e:
        logger.error(f"Error during resume ingestion: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to ingest resume: {str(e)}")

# ==================== PAYMENT GATEWAY & MANDATE API ====================

@app.get("/api/payments/user-plan/{user_id}")
async def get_user_plan_status(user_id: str, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        # Auto-create user profile to prevent breaking
        user = User(id=user_id, email=f"{user_id}@example.com", credits=120.0, is_active_subscriber=False)
        db.add(user)
        db.commit()
        db.refresh(user)
        
    subscription = db.query(UserSubscription).filter(
        UserSubscription.user_id == user_id, 
        UserSubscription.status == "ACTIVE"
    ).first()

    return {
        "user_id": user.id,
        "email": user.email,
        "credits": user.credits,
        "is_active_subscriber": user.is_active_subscriber,
        "plan_id": subscription.plan_id if subscription else None,
        "subscription_id": subscription.subscription_id if subscription else None
    }

@app.post("/api/payments/create-order")
async def create_credits_order(payload: dict, db: Session = Depends(get_db)):
    user_id = payload.get("user_id", "usr_test_default")
    amount = float(payload.get("amount", 299.0)) # Default 299 INR
    
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    import uuid
    order_id = f"ord_{uuid.uuid4().hex[:12]}"
    
    # Register pending transaction
    new_txn = Transaction(
        order_id=order_id,
        user_id=user.id,
        amount=amount,
        status="PENDING",
        payment_type="CREDIT_TOPUP"
    )
    db.add(new_txn)
    db.commit()

    response = payment_service.create_payment_order(
        order_id=order_id,
        amount=amount,
        customer_id=user.id,
        customer_email=user.email
    )
    return response

@app.post("/api/payments/create-subscription")
async def create_autopay_subscription(payload: dict, db: Session = Depends(get_db)):
    user_id = payload.get("user_id", "usr_test_default")
    plan_id = payload.get("plan_id", "copilot_monthly_pro")
    
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    import uuid
    sub_id = f"sub_{uuid.uuid4().hex[:12]}"
    
    # Save pending user subscription
    new_sub = UserSubscription(
        user_id=user.id,
        subscription_id=sub_id,
        plan_id=plan_id,
        status="PENDING"
    )
    db.add(new_sub)
    db.commit()

    response = payment_service.create_subscription_mandate(
        subscription_id=sub_id,
        plan_id=plan_id,
        customer_id=user.id,
        customer_name=user.name or "Candidate",
        customer_email=user.email
    )
    return response

@app.post("/api/payments/webhook")
async def cashfree_webhook(request: Request, db: Session = Depends(get_db)):
    # Verify signature
    signature = request.headers.get("x-webhook-signature", "")
    raw_body = await request.body()
    
    is_valid = payment_service.verify_webhook_signature(raw_body, signature)
    if not is_valid:
        logger.warning("Invalid webhook signature received from Cashfree payload.")
        raise HTTPException(status_code=400, detail="Invalid signature")

    try:
        data = json.loads(raw_body.decode('utf-8'))
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON body")

    event = data.get("event")
    logger.info(f"Received Cashfree Webhook Event: {event}")

    # Handle standard checkout events
    if event == "ORDER_PAID":
        order_details = data.get("order", {})
        order_id = order_details.get("order_id")
        
        txn = db.query(Transaction).filter(Transaction.order_id == order_id).first()
        if txn and txn.status != "SUCCESS":
            txn.status = "SUCCESS"
            # Grant credits: 1 INR = 1 Minute of premium copilot answers
            user = db.query(User).filter(User.id == txn.user_id).first()
            if user:
                user.credits += txn.amount
                logger.info(f"Granted {txn.amount} credits to user {user.id}")
            db.commit()

    # Handle UPI autopay / subscription mandate events
    elif event in ["SUBSCRIPTION_ACTIVATED", "SUBSCRIPTION_CHARGE_SUCCESS"]:
        sub_details = data.get("subscription", {})
        sub_id = sub_details.get("subscription_id")
        
        sub = db.query(UserSubscription).filter(UserSubscription.subscription_id == sub_id).first()
        if sub:
            sub.status = "ACTIVE"
            user = db.query(User).filter(User.id == sub.user_id).first()
            if user:
                user.is_active_subscriber = True
                # Give infinite credits or large token balance for monthly plans
                user.credits = 99999.0
            db.commit()
            logger.info(f"Autopay Mandate Active for user {user.id if user else 'unknown'}")

    return {"status": "processed"}

# ==================== OFFLINE MOCK CHECKOUT SCREEN ====================

@app.get("/api/payments/mock-checkout", response_class=HTMLResponse)
async def mock_checkout_page(
    order_id: str = None, 
    amount: float = 0.0, 
    subscription_id: str = None, 
    plan_id: str = None, 
    is_subscription: bool = False
):
    """
    Renders a premium visual sandbox checkout interface so that users can 
    simulate UPI authorization and order payments without needing active merchants.
    """
    txn_ref = subscription_id if is_subscription else order_id
    txn_type = "UPI AUTOPAY SUBSCRIPTION" if is_subscription else "ONE-TIME TOPUP"
    amount_str = "₹2,999.00 / Month" if is_subscription else f"₹{amount:.2f}"
    
    html_content = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <title>Cashfree UPI Sandboxed Checkout</title>
        <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700&display=swap" rel="stylesheet">
        <style>
            body {{
                background-color: #0b0c10;
                color: #e5e7eb;
                font-family: 'Inter', sans-serif;
                display: flex;
                align-items: center;
                justify-content: center;
                height: 100vh;
                margin: 0;
            }}
            .card {{
                background: rgba(22, 24, 37, 0.9);
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 16px;
                padding: 32px;
                width: 420px;
                box-shadow: 0 10px 30px rgba(0,0,0,0.5);
                text-align: center;
                backdrop-filter: blur(10px);
            }}
            .logo {{
                font-weight: 700;
                font-size: 1.5rem;
                background: linear-gradient(135deg, #6366f1, #06b6d4);
                -webkit-background-clip: text;
                -webkit-text-fill-color: transparent;
                margin-bottom: 24px;
            }}
            .price {{
                font-size: 2.25rem;
                font-weight: 700;
                color: white;
                margin: 12px 0;
            }}
            .details {{
                font-size: 0.85rem;
                color: #9ca3af;
                margin-bottom: 28px;
                background: rgba(255,255,255,0.02);
                padding: 12px;
                border-radius: 8px;
                text-align: left;
            }}
            .btn {{
                background: linear-gradient(135deg, #10b981, #059669);
                color: white;
                border: none;
                padding: 14px 28px;
                border-radius: 8px;
                font-weight: 600;
                width: 100%;
                cursor: pointer;
                font-size: 1rem;
                box-shadow: 0 4px 15px rgba(16, 185, 129, 0.3);
                transition: transform 0.2s;
            }}
            .btn:hover {{
                transform: translateY(-1px);
            }}
            .alert-text {{
                font-size: 0.75rem;
                color: #f59e0b;
                margin-top: 16px;
                display: block;
            }}
        </style>
        <script>
            async function completeMockPayment() {{
                const payload = {{
                    event: "{ 'SUBSCRIPTION_ACTIVATED' if is_subscription else 'ORDER_PAID' }",
                    order: {{
                        order_id: "{order_id}"
                    }},
                    subscription: {{
                        subscription_id: "{subscription_id}"
                    }}
                }};
                
                try {{
                    const res = await fetch('/api/payments/webhook', {{
                        method: 'POST',
                        headers: {{
                            'Content-Type': 'application/json',
                            'x-webhook-signature': 'mock_signature'
                        }},
                        body: JSON.stringify(payload)
                    }});
                    
                    if (res.ok) {{
                        alert("Mock payment completed! Mandate authorized successfully.");
                        window.close();
                    }} else {{
                        alert("Failed to process mock payment.");
                    }}
                }} catch (e) {{
                    alert("Error triggering webhook endpoint: " + e);
                }}
            }}
        </script>
    </head>
    <body>
        <div class="card">
            <div class="logo">CASHFREE SANDBOX</div>
            <div style="font-size: 0.85rem; text-transform: uppercase; color: #9ca3af; letter-spacing: 0.05em;">Transaction Amount</div>
            <div class="price">{amount_str}</div>
            
            <div class="details">
                <strong>Type:</strong> {txn_type}<br/>
                <strong>Ref ID:</strong> {txn_ref}<br/>
                <strong>Gateway:</strong> UPI Autopay / Immediate NetBanking
            </div>
            
            <button class="btn" onclick="completeMockPayment()">Authorize Mandate & Pay</button>
            <span class="alert-text">&#9888; Dev sandbox mode: Triggering this completes the transaction and updates local database credits immediately.</span>
        </div>
    </body>
    </html>
    """
    return html_content

# ==================== WEBSOCKET ====================

@app.websocket("/ws/session/{session_id}")
async def websocket_endpoint(websocket: WebSocket, session_id: str):
    await manager.connect(websocket, session_id)
    try:
        while True:
            data = await websocket.receive_text()
            await manager.handle_message(session_id, data)
    except WebSocketDisconnect:
        manager.disconnect(websocket, session_id)
    except Exception as e:
        logger.error(f"WebSocket session error {session_id}: {e}")
        manager.disconnect(websocket, session_id)
