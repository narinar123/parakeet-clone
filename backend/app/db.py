from datetime import datetime
from sqlalchemy import create_engine, Column, Integer, String, Boolean, DateTime, Float, ForeignKey
from sqlalchemy.orm import declarative_base, sessionmaker, relationship
from app.config import settings

# Determine database engine (SQLite fallback if postgres is not online or URL not configured)
DATABASE_URL = settings.DATABASE_URL
if DATABASE_URL.startswith("postgresql"):
    # Enable SQLite fallback if PostgreSQL connection errors out
    try:
        engine = create_engine(DATABASE_URL, pool_pre_ping=True)
        # Test connection
        connection = engine.connect()
        connection.close()
    except Exception as e:
        print(f"Warning: PostgreSQL connection failed ({e}). Falling back to local SQLite database.")
        DATABASE_URL = "sqlite:///./parakeet_local.db"
        engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
else:
    engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

class User(Base):
    __tablename__ = "users"
    
    id = Column(String, primary_key=True, index=True) # UUID or Auth ID
    email = Column(String, unique=True, index=True, nullable=False)
    name = Column(String, nullable=True)
    credits = Column(Float, default=0.0) # Usage credits in minutes or tokens
    is_active_subscriber = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    # Relationships
    subscriptions = relationship("UserSubscription", back_populates="user")
    transactions = relationship("Transaction", back_populates="user")

class UserSubscription(Base):
    __tablename__ = "user_subscriptions"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String, ForeignKey("users.id"), nullable=False)
    subscription_id = Column(String, unique=True, index=True, nullable=False) # Cashfree Sub ID
    plan_id = Column(String, nullable=False)
    status = Column(String, default="PENDING") # ACTIVE, CANCELLED, EXPIRED
    next_billing_date = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    # Relationships
    user = relationship("User", back_populates="subscriptions")

class Transaction(Base):
    __tablename__ = "transactions"
    
    id = Column(Integer, primary_key=True, index=True)
    order_id = Column(String, unique=True, index=True, nullable=False) # Cashfree Order ID
    user_id = Column(String, ForeignKey("users.id"), nullable=False)
    amount = Column(Float, nullable=False)
    status = Column(String, default="PENDING") # SUCCESS, FAILED, PENDING
    payment_type = Column(String, nullable=False) # CREDIT_TOPUP or SUBSCRIPTION_MANDATE
    created_at = Column(DateTime, default=datetime.utcnow)

    # Relationships
    user = relationship("User", back_populates="transactions")

# Helper to initialize DB tables
def init_db():
    Base.metadata.create_all(bind=engine)
    
    # Create a dummy test user for development if table is empty
    db = SessionLocal()
    try:
        test_user = db.query(User).filter(User.id == "usr_test_default").first()
        if not test_user:
            new_user = User(
                id="usr_test_default",
                email="candidate@example.com",
                name="Jane Candidate",
                credits=120.0, # 120 minutes free credits
                is_active_subscriber=False
            )
            db.add(new_user)
            db.commit()
            print("Default test user created.")
    except Exception as e:
        print(f"Error seeding DB: {e}")
        db.rollback()
    finally:
        db.close()

# Dependency to yield DB sessions
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
