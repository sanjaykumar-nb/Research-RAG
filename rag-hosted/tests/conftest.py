"""Pytest configuration with testcontainers fixtures for integration testing."""
import asyncio
import os
import pytest
import pytest_asyncio
from typing import AsyncGenerator, Generator
from unittest.mock import AsyncMock, MagicMock, patch
import uuid
import tempfile

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.pool import StaticPool
from httpx import AsyncClient, ASGITransport

# Testcontainers
try:
    from testcontainers.postgres import PostgresContainer
    from testcontainers.redis import RedisContainer
    from testcontainers.generic import GenericContainer
    from testcontainers.core.waiting_utils import wait_for_logs
    TESTCONTAINERS_AVAILABLE = True
except ImportError:
    TESTCONTAINERS_AVAILABLE = False
    PostgresContainer = None
    RedisContainer = None
    GenericContainer = None
    wait_for_logs = None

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


# =============================================================================
# Test Settings
# =============================================================================

@pytest.fixture
def test_settings() -> Settings:
    """Create test settings with overridden values."""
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
        QDRANT_COLLECTION_PREFIX="rag_test_",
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


# =============================================================================
# Testcontainers Fixtures (Session-scoped)
# =============================================================================

@pytest.fixture(scope="session")
def event_loop() -> Generator[asyncio.AbstractEventLoop, None, None]:
    """Create event loop for async tests."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture(scope="session")
def postgres_container():
    """Start PostgreSQL container for integration tests."""
    if not TESTCONTAINERS_AVAILABLE:
        pytest.skip("testcontainers not available")
    
    container = PostgresContainer(
        image="postgres:16-alpine",
        username="test",
        password="test",
        dbname="rag_test",
        port=5432,
    )
    container.start()
    yield container
    container.stop()


@pytest.fixture(scope="session")
def redis_container():
    """Start Redis container for integration tests."""
    if not TESTCONTAINERS_AVAILABLE:
        pytest.skip("testcontainers not available")
    
    container = RedisContainer(
        image="redis:7-alpine",
        port=6379,
    )
    container.start()
    yield container
    container.stop()


@pytest.fixture(scope="session")
def qdrant_container():
    """Start Qdrant container for integration tests."""
    if not TESTCONTAINERS_AVAILABLE:
        pytest.skip("testcontainers not available")
    
    container = GenericContainer(
        image="qdrant/qdrant:v1.8.0",
        port=6333,
    )
    container.with_env("QDRANT__SERVICE__HTTP_PORT", "6333")
    container.with_env("QDRANT__SERVICE__GRPC_PORT", "6334")
    container.start()
    # Wait for Qdrant to be ready
    wait_for_logs(container, "HTTP server listening", timeout=30)
    yield container
    container.stop()


@pytest.fixture(scope="session")
def neo4j_container():
    """Start Neo4j container for integration tests."""
    if not TESTCONTAINERS_AVAILABLE:
        pytest.skip("testcontainers not available")
    
    container = GenericContainer(
        image="neo4j:5.19-enterprise",
        port=7687,
    )
    container.with_env("NEO4J_AUTH", "neo4j/testpassword")
    container.with_env("NEO4J_PLUGINS", '["apoc"]')
    container.start()
    wait_for_logs(container, "Started.", timeout=60)
    yield container
    container.stop()


# =============================================================================
# Database Fixtures
# =============================================================================

# Module-level cached path for test database
_test_db_path = None

def _get_test_db_path():
    """Get the cached test database path (created once per test session)."""
    global _test_db_path
    if _test_db_path is None:
        unique_name = f"test_session_{uuid.uuid4().hex}.db"
        _test_db_path = os.path.join(tempfile.gettempdir(), unique_name)
    return _test_db_path


@pytest.fixture(scope="session")
def test_db_url():
    """Create a unique file-based SQLite database for the test session (cached)."""
    db_path = _get_test_db_path()
    yield f"sqlite+aiosqlite:///{_test_db_path}"
    # Cleanup after all tests
    try:
        if _test_db_path and os.path.exists(_test_db_path):
            os.unlink(_test_db_path)
    except (OSError, PermissionError):
        pass


@pytest.fixture(scope="session")
async def shared_engine(test_db_url):
    """Create shared database engine for the test session."""
    engine = create_async_engine(
        test_db_url,
        echo=False,
        poolclass=StaticPool,
    )
    # Create tables once per test session
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
async def test_session(shared_engine) -> AsyncGenerator[AsyncSession, None]:
    """Create test database session with transaction rollback for isolation."""
    async with shared_engine.connect() as conn:
        trans = await conn.begin()
        session = AsyncSession(bind=conn, expire_on_commit=False, join_transaction_mode="create_savepoint")
        try:
            yield session
        finally:
            await trans.rollback()
            await session.close()


# =============================================================================
# Mock External Services Fixtures
# =============================================================================

@pytest.fixture
def mock_qdrant():
    """Mock Qdrant client for unit tests."""
    with patch("rag.services.embedding.QdrantClient") as mock:
        client = AsyncMock()
        client.get_collections.return_value = MagicMock(collections=[])
        client.create_collection.return_value = True
        client.create_payload_index.return_value = True
        client.upsert.return_value = MagicMock(status="completed")
        client.search.return_value = []
        client.delete.return_value = MagicMock(status="completed")
        mock.return_value = client
        yield client


@pytest.fixture
def mock_neo4j():
    """Mock Neo4j driver for unit tests."""
    with patch("rag.services.knowledge_graph.AsyncGraphDatabase") as mock:
        driver = AsyncMock()
        session = AsyncMock()
        driver.session.return_value.__aenter__.return_value = session
        session.run.return_value = AsyncMock()
        mock.driver.return_value = driver
        yield driver


@pytest.fixture
def mock_redis():
    """Mock Redis client for unit tests."""
    with patch("rag.services.cache.redis.asyncio.Redis") as mock:
        client = AsyncMock()
        client.ping.return_value = True
        client.get.return_value = None
        client.setex.return_value = True
        client.delete.return_value = True
        client.keys.return_value = []
        client.close.return_value = None
        mock.from_url.return_value = client
        yield client


@pytest.fixture
def mock_groq():
    """Mock Groq LLM for unit tests."""
    with patch("rag.services.rag_agent.ChatGroq") as mock:
        llm = AsyncMock()
        llm.ainvoke.return_value = MagicMock(content="Test response")
        llm.astream.return_value = [MagicMock(content="Test "), MagicMock(content="response")]
        mock.return_value = llm
        yield llm


@pytest.fixture
def mock_embedding_model():
    """Mock sentence-transformers for unit tests."""
    with patch("rag.services.embedding.SentenceTransformer") as mock:
        model = MagicMock()
        model.encode.return_value = [[0.1] * 384]  # 384-dim embeddings
        mock.return_value = model
        yield model


# =============================================================================
# API Client Fixtures
# =============================================================================

@pytest_asyncio.fixture
async def api_client(test_session) -> AsyncGenerator[AsyncClient, None]:
    """Create test API client with database session override."""
    from rag.database import get_db
    
    async def override_get_db():
        yield test_session
    
    app.dependency_overrides[get_db] = override_get_db
    
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    
    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def authenticated_client(api_client, test_session):
    """Create authenticated test client."""
    # Register and login
    register_resp = await api_client.post("/api/v1/auth/register", json={
        "email": "test@example.com",
        "password": "password123",
        "full_name": "Test User",
    })
    assert register_resp.status_code == 201
    
    login_resp = await api_client.post("/api/v1/auth/login", json={
        "email": "test@example.com",
        "password": "password123",
    })
    assert login_resp.status_code == 200
    
    token = login_resp.json()["access_token"]
    api_client.headers.update({"Authorization": f"Bearer {token}"})
    
    yield api_client


# =============================================================================
# Sample Data Fixtures
# =============================================================================

@pytest.fixture
def sample_user():
    """Create a sample user."""
    return User(
        id=uuid.uuid4(),
        email="test@example.com",
        hashed_password=hash_password("password123"),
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


# =============================================================================
# Utility Fixtures
# =============================================================================

@pytest.fixture
def mock_time():
    """Mock time for testing time-dependent code."""
    with patch("time.time") as mock:
        mock.return_value = 1700000000.0
        yield mock


@pytest.fixture
def faker():
    """Provide Faker instance for test data generation."""
    from faker import Faker
    return Faker()


# =============================================================================
# Test Configuration
# =============================================================================

def pytest_configure(config):
    """Configure pytest."""
    config.addinivalue_line(
        "markers", "unit: Unit tests (fast, no external dependencies)"
    )
    config.addinivalue_line(
        "markers", "integration: Integration tests (requires testcontainers)"
    )
    config.addinivalue_line(
        "markers", "slow: Slow tests (may take >5s)"
    )
    config.addinivalue_line(
        "markers", "requires_redis: Tests requiring Redis"
    )
    config.addinivalue_line(
        "markers", "requires_postgres: Tests requiring PostgreSQL"
    )
    config.addinivalue_line(
        "markers", "requires_qdrant: Tests requiring Qdrant"
    )
    config.addinivalue_line(
        "markers", "requires_neo4j: Tests requiring Neo4j"
    )


def pytest_collection_modifyitems(config, items):
    """Modify test collection to add markers based on fixture usage."""
    for item in items:
        # Mark tests using testcontainers as integration
        if any(fixture in item.fixturenames for fixture in 
               ["postgres_container", "redis_container", "qdrant_container", "neo4j_container"]):
            item.add_marker(pytest.mark.integration)
        
        # Mark tests using mock_* as unit
        if any(fixture in item.fixturenames for fixture in 
               ["mock_qdrant", "mock_neo4j", "mock_redis", "mock_groq", "mock_embedding_model"]):
            item.add_marker(pytest.mark.unit)


# =============================================================================
# Skip Conditions
# =============================================================================

def pytest_runtest_setup(item):
    """Skip tests based on available dependencies."""
    # Skip testcontainers tests if not available
    if "integration" in item.keywords and not TESTCONTAINERS_AVAILABLE:
        pytest.skip("testcontainers not available")
    
    # Skip slow tests unless --run-slow is passed
    if "slow" in item.keywords and not item.config.getoption("--run-slow", default=False):
        pytest.skip("need --run-slow option to run")


def pytest_addoption(parser):
    """Add custom command line options."""
    parser.addoption(
        "--run-slow", action="store_true", default=False,
        help="Run slow tests"
    )
    parser.addoption(
        "--run-integration", action="store_true", default=False,
        help="Run integration tests with testcontainers"
    )


# =============================================================================
# Async Test Utilities
# =============================================================================

@pytest.fixture
def async_mock():
    """Create an AsyncMock."""
    return AsyncMock()


class AsyncContextManager:
    """Helper for creating async context managers in mocks."""
    
    def __init__(self, return_value):
        self.return_value = return_value
    
    async def __aenter__(self):
        return self.return_value
    
    async def __aexit__(self, *args):
        pass


@pytest.fixture
def async_context_manager():
    """Create an async context manager helper."""
    return AsyncContextManager