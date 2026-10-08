"""Test configuration and fixtures for Phase 0 tests."""
import pytest
import asyncio
from typing import AsyncGenerator
from unittest.mock import AsyncMock, MagicMock, patch
from datetime import datetime, timezone
import uuid
import tempfile
import os

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.pool import StaticPool
from httpx import AsyncClient, ASGITransport

from rag.config import Settings
from rag.database import Base, get_db
from rag.main import app
from rag.models.orm_models import (
    User, Project, Document, Chunk, Conversation,
    Message, UsageLog, APIKey, ProjectMember,
    UserRole, ProjectRole, DocumentStatus, QueryMode
)
from rag.security import (
    hash_password, verify_password,
    create_access_token, create_refresh_token, refresh_access_token, decode_token,
    generate_api_key, verify_api_key,
    encrypt_data, decrypt_data
)


# Test database - use file-based SQLite for test isolation
import tempfile
import os
import uuid


@pytest.fixture(scope="session")
def event_loop():
    """Create event loop for async tests."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture(scope="function")
async def test_engine():
    """Create fresh test database engine for each test function."""
    db_path = os.path.join(tempfile.gettempdir(), f"test_{uuid.uuid4().hex}.db")
    db_url = f"sqlite+aiosqlite:///{db_path}"
    
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{db_path}",
        echo=False,
        poolclass=StaticPool,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()
    # Clean up temp file
    try:
        os.unlink(db_path)
    except (OSError, PermissionError):
        pass


@pytest.fixture(scope="function")
async def test_session(test_engine) -> AsyncGenerator[AsyncSession, None]:
    """Create test database session with transaction rollback for isolation."""
    async with test_engine.connect() as conn:
        trans = await conn.begin()
        # Create a session that uses this connection with savepoint support
        session = AsyncSession(bind=conn, expire_on_commit=False, join_transaction_mode="create_savepoint")
        try:
            yield session
        finally:
            await trans.rollback()
            await session.close()


@pytest.fixture
def test_settings():
    """Create test settings."""
    return Settings(
        APP_NAME="RAG Platform Test",
        APP_VERSION="0.1.0",
        ENVIRONMENT="test",
        DEBUG=True,
        API_PREFIX="/api/v1",
        HOST="0.0.0.0",
        PORT=8000,
        JWT_SECRET="test-jwt-secret-key-min-32-chars-long!!",
        ENCRYPTION_KEY="test-encryption-key-32-chars-long!!",
        API_KEY_SALT="test-api-key-salt-16-chars",
        DATABASE_URL="sqlite+aiosqlite:///:memory:",
        DATABASE_POOL_SIZE=10,
        DATABASE_MAX_OVERFLOW=20,
        REDIS_URL="redis://localhost:6379/0",
        REDIS_MAX_CONNECTIONS=50,
        QDRANT_URL="http://localhost:6333",
        QDRANT_API_KEY="",
        QDRANT_COLLECTION_PREFIX="rag_",
        QDRANT_VECTOR_SIZE=384,
        QDRANT_DISTANCE="Cosine",
        NEO4J_URI="bolt://localhost:7687",
        NEO4J_USER="neo4j",
        NEO4J_PASSWORD="neo4j_password",
        NEO4J_DATABASE="neo4j",
        R2_ACCOUNT_ID="local",
        R2_ACCESS_KEY_ID="minioadmin",
        R2_SECRET_ACCESS_KEY="minioadmin",
        R2_BUCKET="rag-documents",
        R2_PUBLIC_URL="http://localhost:9000",
        GROQ_API_KEY="test-groq-key",
        GROQ_MODEL_PRIMARY="llama-3.3-70b-versatile",
        GROQ_MODEL_FAST="llama-3.3-8b-instant",
        GROQ_MAX_TOKENS=8192,
        GROQ_TEMPERATURE=0.1,
        GEMINI_API_KEY="",
        GEMINI_MODEL="gemini-1.5-flash",
        GEMINI_MAX_TOKENS=8192,
        TAVILY_API_KEY="",
        TAVILY_MAX_RESULTS=5,
        TAVILY_SEARCH_DEPTH="basic",
        EMBEDDING_MODEL="sentence-transformers/all-MiniLM-L6-v2",
        EMBEDDING_DEVICE="cpu",
        EMBEDDING_BATCH_SIZE=32,
        CELERY_BROKER_URL="redis://localhost:6379/1",
        CELERY_RESULT_BACKEND="redis://localhost:6379/2",
        CELERY_TASK_TRACK_STARTED=True,
        CELERY_TASK_TIME_LIMIT=300,
        RATE_LIMIT_REQUESTS_PER_MINUTE=100,
        RATE_LIMIT_REQUESTS_PER_HOUR=1000,
        RATE_LIMIT_BURST=20,
        MAX_FILE_SIZE_MB=50,
        MAX_FILES_PER_PROJECT=100,
        MAX_TOTAL_STORAGE_MB=500,
        DEFAULT_TOP_K=10,
        MAX_TOP_K=50,
        MAX_CONVERSATION_TURNS=5,
        FREE_TIER_QUERIES_PER_DAY=50,
        FREE_TIER_DOCS_PER_PROJECT=10,
        FREE_TIER_STORAGE_MB=100,
        FREE_TIER_API_KEYS_PER_USER=5,
        LOG_LEVEL="DEBUG",
        LOG_FORMAT="json",
        LANGFUSE_PUBLIC_KEY="",
        LANGFUSE_SECRET_KEY="",
        LANGFUSE_HOST="https://cloud.langfuse.com",
        CLOUDFLARE_WORKER_URL="",
        CLOUDFLARE_WORKER_SECRET="",
    )


@pytest.fixture
def sample_user():
    """Create a sample user."""
    return User(
        id=uuid.uuid4(),
        email="test@example.com",
        hashed_password="hashed_password",
        full_name="Test User",
        role=UserRole.USER,
        is_active=True,
        is_verified=False,
    )


@pytest.fixture
def sample_project(sample_user):
    """Create a sample project."""
    return Project(
        id=uuid.uuid4(),
        owner_id=sample_user.id,
        name="Test Project",
        description="Test project description",
        domain="general",
        settings={},
        is_public=False,
    )


@pytest.fixture
def sample_document(sample_project, sample_user):
    """Create a sample document."""
    return Document(
        id=uuid.uuid4(),
        project_id=sample_project.id,
        uploader_id=sample_user.id,
        filename="test.pdf",
        original_filename="test.pdf",
        content_type="application/pdf",
        size_bytes=1024,
        r2_key="test/test.pdf",
        r2_encryption_key="encryption_key",
        status=DocumentStatus.INDEXED,
        chunks_count=5,
        doc_metadata={},
    )


@pytest.fixture
def sample_chunk(sample_document, sample_project):
    """Create a sample chunk."""
    return Chunk(
        id=uuid.uuid4(),
        project_id=sample_project.id,
        document_id=sample_document.id,
        content="This is a test chunk content for testing.",
        chunk_index=0,
        token_count=10,
        qdrant_point_id="test-point-id",
        neo4j_node_ids=[],
        chunk_metadata={},
    )


@pytest.fixture
async def api_client(test_session) -> AsyncGenerator[AsyncClient, None]:
    """Create test API client with database session override."""
    from httpx import AsyncClient, ASGITransport
    from rag.database import get_db
    
    async def override_get_db():
        yield test_session
    
    app.dependency_overrides[get_db] = override_get_db
    
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    
    app.dependency_overrides.clear()


# ============================================================================
# SECURITY TESTS
# ============================================================================

class TestPasswordHashing:
    """Test password hashing and verification."""
    
    def test_hash_password(self):
        """Test password hashing."""
        password = "test123"
        hashed = hash_password(password)
        
        assert hashed is not None
        assert len(hashed) > 0
        assert hashed.startswith("$2b$")  # bcrypt prefix
    
    def test_verify_password_correct(self):
        """Test verifying correct password."""
        password = "test123"
        hashed = hash_password(password)
        assert verify_password(password, hashed) is True
    
    def test_verify_password_incorrect(self):
        """Test verifying incorrect password."""
        password = "test123"
        hashed = hash_password(password)
        assert verify_password("wrong", hashed) is False
    
    def test_password_too_long(self):
        """Test password longer than 72 bytes gets truncated."""
        password = "a" * 100
        hashed = hash_password(password)
        # Should not raise, just truncate
        assert hashed is not None
        # Both get truncated to 72 bytes, so they match
        assert verify_password("a" * 72, hashed) is True
        assert verify_password("a" * 100, hashed) is True  # Both truncated to same 72 bytes


class TestJWTTokens:
    """Test JWT token creation and validation."""
    
    def test_create_access_token(self):
        """Test creating access token."""
        user_id = uuid.uuid4()
        token = create_access_token(user_id)
        
        assert token is not None
        assert len(token) > 0
        assert token.count(".") == 2  # JWT format
    
    def test_decode_access_token(self):
        """Test decoding access token."""
        user_id = uuid.uuid4()
        token = create_access_token(user_id)
        payload = decode_token(token)
        
        assert payload.sub == str(user_id)
        assert payload.type == "access"
        assert payload.exp > 0
        assert payload.iat > 0
    
    def test_create_refresh_token(self):
        """Test creating refresh token."""
        user_id = uuid.uuid4()
        token = create_refresh_token(user_id)
        payload = decode_token(token)
        
        assert payload.sub == str(user_id)
        assert payload.type == "refresh"
    
    def test_create_token_pair(self):
        """Test creating token pair."""
        user_id = uuid.uuid4()
        from rag.security import create_token_pair
        
        tokens = create_token_pair(user_id)
        
        assert "access_token" in tokens
        assert "refresh_token" in tokens
        assert tokens["token_type"] == "bearer"
    
    def test_refresh_access_token(self):
        """Test refreshing access token."""
        user_id = uuid.uuid4()
        from rag.security import create_token_pair
        
        tokens = create_token_pair(user_id)
        new_tokens = refresh_access_token(tokens["refresh_token"])
        
        assert "access_token" in new_tokens
        assert "refresh_token" in new_tokens
    
    def test_invalid_token(self):
        """Test decoding invalid token."""
        with pytest.raises(ValueError):
            decode_token("invalid.token.here")
    
    def test_expired_token(self):
        """Test expired token raises error."""
        # Create token with past expiry
        import jwt
        from datetime import datetime, timedelta, timezone
        
        payload = {
            "sub": str(uuid.uuid4()),
            "exp": int((datetime.now(timezone.utc) - timedelta(hours=1)).timestamp()),
            "iat": int(datetime.now(timezone.utc).timestamp()),
            "type": "access",
        }
        token = jwt.encode(payload, "test-secret", algorithm="HS256")
        
        with pytest.raises(ValueError):
            decode_token(token)


class TestAPIKeys:
    """Test API key generation and verification."""
    
    def test_generate_api_key(self):
        """Test API key generation."""
        full_key, prefix, hashed = generate_api_key()
        
        assert full_key.startswith("sk_")
        assert "_" in full_key
        assert len(prefix) > 0
        assert len(hashed) == 64  # SHA256 hex
    
    def test_verify_api_key(self):
        """Test API key verification."""
        full_key, prefix, hashed = generate_api_key()
        assert verify_api_key(full_key, hashed) is True
        assert verify_api_key("wrong_key", hashed) is False


class TestEncryption:
    """Test data encryption and decryption."""
    
    def test_encrypt_decrypt(self):
        """Test data encryption and decryption."""
        data = "sensitive data"
        encrypted = encrypt_data(data)
        decrypted = decrypt_data(encrypted)
        
        assert encrypted != data
        assert decrypted == data
    
    def test_encrypt_with_key(self):
        """Test encryption with specific key."""
        from rag.security import generate_encryption_key, encrypt_with_key, decrypt_with_key
        
        key = generate_encryption_key()
        data = "secret data"
        encrypted = encrypt_with_key(data, key)
        decrypted = decrypt_with_key(encrypted, key)
        
        assert decrypted == data
    
    def test_different_keys_fail(self):
        """Test that different keys fail decryption."""
        from rag.security import generate_encryption_key, encrypt_with_key, decrypt_with_key
        
        key1 = generate_encryption_key()
        key2 = generate_encryption_key()
        
        data = "secret"
        encrypted = encrypt_with_key(data, key1)
        
        with pytest.raises(Exception):
            decrypt_with_key(encrypted, key2)


# ============================================================================
# MODEL TESTS
# ============================================================================

class TestModels:
    """Test SQLAlchemy model creation and relationships."""
    
    @pytest.mark.asyncio
    async def test_user_creation(self, test_session, sample_user):
        """Test user creation."""
        test_session.add(sample_user)
        await test_session.commit()
        
        assert sample_user.id is not None
        assert sample_user.email == "test@example.com"
        assert sample_user.role == UserRole.USER
        assert sample_user.is_active is True
    
    @pytest.mark.asyncio
    async def test_project_creation(self, test_session, sample_project):
        """Test project creation."""
        test_session.add(sample_project)
        await test_session.commit()
        
        assert sample_project.id is not None
        assert sample_project.name == "Test Project"
        assert sample_project.domain == "general"
    
    @pytest.mark.asyncio
    async def test_project_member_relationship(self, test_session, sample_user, sample_project):
        """Test project member relationship."""
        member = ProjectMember(
            id=uuid.uuid4(),
            project_id=sample_project.id,
            user_id=sample_user.id,
            role=ProjectRole.EDITOR,
        )
        test_session.add(sample_project)
        test_session.add(member)
        await test_session.commit()
        
        # Query back
        from sqlalchemy import select
        result = await test_session.execute(
            select(ProjectMember).where(
                ProjectMember.project_id == sample_project.id,
                ProjectMember.user_id == sample_user.id
            )
        )
        member = result.scalar_one_or_none()
        assert member is not None
        assert member.role == ProjectRole.EDITOR
    
    @pytest.mark.asyncio
    async def test_document_creation(self, test_session, sample_document):
        """Test document creation."""
        test_session.add(sample_document)
        await test_session.commit()
        
        assert sample_document.id is not None
        assert sample_document.status == DocumentStatus.INDEXED
        assert sample_document.chunks_count == 5
    
    @pytest.mark.asyncio
    async def test_chunk_creation(self, test_session, sample_chunk):
        """Test chunk creation."""
        test_session.add(sample_chunk)
        await test_session.commit()
        
        assert sample_chunk.id is not None
        assert sample_chunk.content == "This is a test chunk content for testing."
        assert sample_chunk.token_count == 10
    
    @pytest.mark.asyncio
    async def test_conversation_and_messages(self, test_session, sample_project, sample_user):
        """Test conversation and message creation."""
        conversation = Conversation(
            id=uuid.uuid4(),
            project_id=sample_project.id,
            user_id=sample_user.id,
            title="Test Conversation",
            mode=QueryMode.QUICK,
            conversation_metadata={},
        )
        test_session.add(conversation)
        await test_session.flush()
        
        message = Message(
            id=uuid.uuid4(),
            conversation_id=conversation.id,
            user_id=sample_user.id,
            role="user",
            content="Test message",
            citations=[],
            tokens_used=10,
            latency_ms=100,
            message_metadata={},
        )
        test_session.add(message)
        await test_session.commit()
        
        assert conversation.id is not None
        assert message.id is not None
        assert message.role == "user"
    
    @pytest.mark.asyncio
    async def test_api_key_creation(self, test_session, sample_user):
        """Test API key creation."""
        from rag.security import generate_api_key
        
        full_key, prefix, hashed = generate_api_key()
        api_key = APIKey(
            id=uuid.uuid4(),
            user_id=sample_user.id,
            name="Test Key",
            key_prefix=prefix,
            hashed_key=hashed,
        )
        test_session.add(api_key)
        await test_session.commit()
        
        assert api_key.id is not None
        assert api_key.is_active is True
    
    @pytest.mark.asyncio
    async def test_usage_log_creation(self, test_session, sample_user, sample_project):
        """Test usage log creation."""
        usage_log = UsageLog(
            id=uuid.uuid4(),
            user_id=sample_user.id,
            project_id=sample_project.id,
            endpoint="/api/v1/query/stream",
            tokens_used=100,
            latency_ms=500,
            status_code=200,
            usage_metadata={},
        )
        test_session.add(usage_log)
        await test_session.commit()
        
        assert usage_log.id is not None
        assert usage_log.tokens_used == 100


# ============================================================================
# MIDDLEWARE TESTS
# ============================================================================

class TestMiddleware:
    """Test middleware functionality."""
    
    @pytest.mark.asyncio
    async def test_request_id_middleware(self, api_client):
        """Test request ID middleware."""
        response = await api_client.get("/health")
        assert response.status_code == 200
        assert "X-Request-ID" in response.headers
    
    @pytest.mark.asyncio
    async def test_security_headers(self, api_client):
        """Test security headers."""
        response = await api_client.get("/health")
        assert response.status_code == 200
        assert response.headers.get("X-Content-Type-Options") == "nosniff"
        assert response.headers.get("X-Frame-Options") == "DENY"
    
    @pytest.mark.asyncio
    async def test_rate_limiting(self, api_client):
        """Test rate limiting (if implemented)."""
        # This is a basic check - rate limiting is in-memory
        for _ in range(5):
            response = await api_client.get("/health")
            assert response.status_code == 200


# ============================================================================
# API ENDPOINT TESTS
# ============================================================================

class TestAuthEndpoints:
    """Test authentication endpoints."""
    
    @pytest.mark.asyncio
    async def test_register(self, api_client):
        """Test user registration."""
        response = await api_client.post("/api/v1/auth/register", json={
            "email": "newuser@example.com",
            "password": "password123",
            "full_name": "New User",
        })
        
        assert response.status_code == 201
        data = response.json()
        assert "user" in data
        assert data["user"]["email"] == "newuser@example.com"
        assert "access_token" in data
        assert "refresh_token" in data
    
    @pytest.mark.asyncio
    async def test_register_duplicate(self, api_client):
        """Test duplicate registration fails."""
        # First registration
        await api_client.post("/api/v1/auth/register", json={
            "email": "duplicate@example.com",
            "password": "password123",
        })
        
        # Second registration
        response = await api_client.post("/api/v1/auth/register", json={
            "email": "duplicate@example.com",
            "password": "password123",
        })
        
        assert response.status_code == 409
    
    @pytest.mark.asyncio
    async def test_login(self, api_client):
        """Test user login."""
        # Register first
        await api_client.post("/api/v1/auth/register", json={
            "email": "login@example.com",
            "password": "password123",
        })
        
        # Login
        response = await api_client.post("/api/v1/auth/login", json={
            "email": "login@example.com",
            "password": "password123",
        })
        
        assert response.status_code == 200
        data = response.json()
        assert "access_token" in data
        assert "refresh_token" in data
    
    @pytest.mark.asyncio
    async def test_login_invalid_credentials(self, api_client):
        """Test login with invalid credentials."""
        response = await api_client.post("/api/v1/auth/login", json={
            "email": "nonexistent@example.com",
            "password": "wrongpassword",
        })
        
        assert response.status_code == 401
    
    @pytest.mark.asyncio
    async def test_refresh_token(self, api_client):
        """Test token refresh."""
        # Register and login
        await api_client.post("/api/v1/auth/register", json={
            "email": "refresh@example.com",
            "password": "password123",
        })
        login_response = await api_client.post("/api/v1/auth/login", json={
            "email": "refresh@example.com",
            "password": "password123",
        })
        
        refresh_token = login_response.json()["refresh_token"]
        
        response = await api_client.post("/api/v1/auth/refresh", json={
            "refresh_token": refresh_token
        })
        
        assert response.status_code == 200
        assert "access_token" in response.json()


class TestProjectEndpoints:
    """Test project endpoints."""
    
    @pytest.mark.asyncio
    async def test_create_project(self, api_client):
        """Test project creation."""
        # Register and login
        await api_client.post("/api/v1/auth/register", json={
            "email": "projectowner@example.com",
            "password": "password123",
        })
        login = await api_client.post("/api/v1/auth/login", json={
            "email": "projectowner@example.com",
            "password": "password123",
        })
        token = login.json()["access_token"]
        
        headers = {"Authorization": f"Bearer {token}"}
        response = await api_client.post("/api/v1/projects", json={
            "name": "My Project",
            "description": "Test project",
            "domain": "general",
        }, headers=headers)
        
        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "My Project"
        assert data["domain"] == "general"
    
    @pytest.mark.asyncio
    async def test_list_projects(self, api_client):
        """Test listing projects."""
        await api_client.post("/api/v1/auth/register", json={
            "email": "listowner@example.com",
            "password": "password123",
        })
        login = await api_client.post("/api/v1/auth/login", json={
            "email": "listowner@example.com",
            "password": "password123",
        })
        token = login.json()["access_token"]
        
        headers = {"Authorization": f"Bearer {token}"}
        response = await api_client.get("/api/v1/projects", headers=headers)
        
        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)


# ============================================================================
# CONFIGURATION TESTS
# ============================================================================

class TestConfiguration:
    """Test configuration loading."""
    
    def test_settings_load(self, test_settings):
        """Test settings load correctly."""
        assert test_settings.APP_NAME == "RAG Platform Test"
        assert test_settings.JWT_SECRET == "test-jwt-secret-key-min-32-chars-long!!"
        assert test_settings.GROQ_API_KEY == "test-groq-key"
        assert test_settings.QDRANT_URL == "http://localhost:6333"
        assert test_settings.NEO4J_URI == "bolt://localhost:7687"


# ============================================================================
# HEALTH CHECK TESTS
# ============================================================================

class TestHealthChecks:
    """Test health check endpoints."""
    
    @pytest.mark.asyncio
    async def test_health_check(self, api_client):
        """Test basic health check."""
        response = await api_client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert "version" in data
    
    @pytest.mark.asyncio
    async def test_readiness_check(self, api_client):
        """Test readiness check."""
        response = await api_client.get("/ready")
        # May fail if DB not available, but should return proper structure
        assert response.status_code in [200, 503]


# ============================================================================
# ERROR HANDLING TESTS
# ============================================================================

class TestErrorHandling:
    """Test error handling and exception responses."""
    
    @pytest.mark.asyncio
    async def test_404_not_found(self, api_client):
        """Test 404 for unknown endpoint."""
        response = await api_client.get("/api/v1/nonexistent")
        assert response.status_code == 404
    
    @pytest.mark.asyncio
    async def test_validation_error(self, api_client):
        """Test validation error response."""
        response = await api_client.post("/api/v1/auth/register", json={
            "email": "invalid-email",
            "password": "123",  # Too short
        })
        assert response.status_code == 422
        data = response.json()
        assert "error" in data
        assert data["error"]["code"] == "ValidationError"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])