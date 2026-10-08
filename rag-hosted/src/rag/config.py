"""Application configuration using Pydantic Settings."""
from functools import lru_cache
from typing import List, Optional
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""
    
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )
    
    # Application
    APP_NAME: str = "RAG Platform"
    APP_VERSION: str = "0.1.0"
    ENVIRONMENT: str = "development"
    DEBUG: bool = False

    # API
    API_PREFIX: str = "/api/v1"
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    ALLOWED_ORIGINS: List[str] = []
    
    # Security
    JWT_SECRET: str = Field(..., description="JWT signing secret")
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    PASSWORD_HASH_ROUNDS: int = 12
    API_KEY_PREFIX: str = "sk_"
    API_KEY_SALT: str = Field(..., description="Salt for API key hashing")
    ENCRYPTION_KEY: str = Field(..., description="Encryption key for sensitive data")
    
    # Database
    DATABASE_URL: str = Field(..., description="PostgreSQL async connection string")
    DATABASE_POOL_SIZE: int = 10
    DATABASE_MAX_OVERFLOW: int = 20
    
    # Redis
    REDIS_URL: str = Field(..., description="Redis connection string")
    REDIS_MAX_CONNECTIONS: int = 50
    
    # Qdrant Cloud
    QDRANT_URL: str = Field(..., description="Qdrant Cloud URL")
    QDRANT_API_KEY: str = Field(..., description="Qdrant API key")
    QDRANT_COLLECTION_NAME: str = "rag_documents"  # single shared collection, tenant-scoped by project_id payload filter
    QDRANT_VECTOR_SIZE: int = 384  # all-MiniLM-L6-v2
    QDRANT_DISTANCE: str = "Cosine"
    FAISS_HNSW_M: int = 16
    FAISS_EF_CONSTRUCTION: int = 100
    FAISS_EF_SEARCH: int = 64

    # Object storage - any S3-compatible provider (Backblaze B2, Cloudflare R2,
    # MinIO, AWS S3...). B2 and R2 shape their endpoint URLs differently (B2 is
    # per-region, R2 is per-account-subdomain) so the endpoint is taken as a
    # full URL rather than assembled from an account id.
    S3_ENDPOINT_URL: str = Field(..., description="S3-compatible endpoint URL")
    S3_ACCESS_KEY_ID: str = Field(..., description="S3-compatible access key ID")
    S3_SECRET_ACCESS_KEY: str = Field(..., description="S3-compatible secret access key")
    S3_BUCKET: str = Field(..., description="Storage bucket name")
    S3_REGION: str = "auto"  # B2 needs its real region, e.g. "us-west-004"
    S3_PUBLIC_URL: Optional[str] = None
    
    # Groq (Primary LLM)
    GROQ_API_KEY: str = Field(..., description="Groq API key")
    GROQ_MODEL_PRIMARY: str = "llama-3.3-70b-versatile"
    GROQ_MODEL_FAST: str = "llama-3.3-8b-instant"
    GROQ_MAX_TOKENS: int = 8192
    GROQ_TEMPERATURE: float = 0.1

    # Tavily Web Search
    TAVILY_API_KEY: Optional[str] = None
    TAVILY_MAX_RESULTS: int = 5
    TAVILY_SEARCH_DEPTH: str = "basic"
    
    # Embedding Model (hosted via Hugging Face Inference API - see services/embedding.py)
    EMBEDDING_MODEL: str = "sentence-transformers/all-MiniLM-L6-v2"
    EMBEDDING_BATCH_SIZE: int = 32
    HF_API_TOKEN: Optional[str] = None

    # Rate Limiting
    RATE_LIMIT_REQUESTS_PER_MINUTE: int = 100
    RATE_LIMIT_REQUESTS_PER_HOUR: int = 1000
    RATE_LIMIT_BURST: int = 20
    
    # File Upload
    MAX_FILE_SIZE_MB: int = 50
    MAX_FILES_PER_PROJECT: int = 100
    MAX_TOTAL_STORAGE_MB: int = 500
    ALLOWED_MIME_TYPES: List[str] = [
        "application/pdf",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "text/plain",
        "text/markdown",
        "text/x-python",
        "text/x-javascript",
        "text/x-typescript",
        "application/json",
    ]
    
    # Query Limits
    DEFAULT_TOP_K: int = 10
    MAX_TOP_K: int = 50
    MAX_CONVERSATION_TURNS: int = 5
    
    # Free Tier Limits
    FREE_TIER_QUERIES_PER_DAY: int = 50
    FREE_TIER_DOCS_PER_PROJECT: int = 10
    FREE_TIER_STORAGE_MB: int = 100
    FREE_TIER_API_KEYS_PER_USER: int = 5
    
    # Logging
    LOG_LEVEL: str = "INFO"
    LOG_FORMAT: str = "json"


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()


settings = get_settings()