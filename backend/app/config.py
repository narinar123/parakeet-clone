import os
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    PROJECT_NAME: str = "ParakeetAI Backend"
    
    # Database
    DATABASE_URL: str = "postgresql://parakeet:parakeet_password@localhost:5432/parakeet_db"
    
    # Redis
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    
    # Qdrant (Vector DB)
    QDRANT_HOST: str = "localhost"
    QDRANT_PORT: int = 6333
    QDRANT_COLLECTION: str = "candidate_context"
    
    # LLM APIs
    OPENAI_API_KEY: str = ""
    ANTHROPIC_API_KEY: str = ""
    
    # Default parameters
    DEFAULT_LLM_MODEL: str = "gpt-4o"
    
    # Cashfree Payments API Config
    CASHFREE_APP_ID: str = "TEST1029481029b" # Dev default
    CASHFREE_SECRET_KEY: str = "cf_secret_key_placeholder"
    CASHFREE_API_ENV: str = "sandbox" # 'sandbox' or 'production'

    class Config:
        env_file = ".env"
        extra = "ignore"

settings = Settings()
