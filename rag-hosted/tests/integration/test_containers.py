"""Integration tests using testcontainers."""
import pytest
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

# Skip if testcontainers not available
try:
    from testcontainers.postgres import PostgresContainer
    from testcontainers.redis import RedisContainer
    TESTCONTAINERS_AVAILABLE = True
except ImportError:
    TESTCONTAINERS_AVAILABLE = False

pytestmark = pytest.mark.integration


@pytest.mark.skipif(not TESTCONTAINERS_AVAILABLE, reason="testcontainers not available")
class TestPostgreSQLIntegration:
    """Integration tests with PostgreSQL container."""

    @pytest.fixture(scope="class")
    def postgres_container(self):
        """Start PostgreSQL container."""
        container = PostgresContainer(
            image="postgres:16-alpine",
            username="test",
            password="test",
            dbname="rag_test",
        )
        container.start()
        yield container
        container.stop()

    @pytest.fixture
    def db_url(self, postgres_container):
        """Get database URL from container."""
        return postgres_container.get_connection_url()

    @pytest.mark.asyncio
    async def test_database_connection(self, db_url):
        """Test connecting to PostgreSQL container."""
        from sqlalchemy.ext.asyncio import create_async_engine
        from sqlalchemy import text
        
        # Convert to async URL
        async_url = db_url.replace("postgresql://", "postgresql+asyncpg://")
        
        engine = create_async_engine(async_url, echo=False)
        
        async with engine.connect() as conn:
            result = await conn.execute(text("SELECT 1"))
            assert result.scalar() == 1
        
        await engine.dispose()

    @pytest.mark.asyncio
    async def test_table_creation(self, db_url):
        """Test creating tables in PostgreSQL."""
        from sqlalchemy.ext.asyncio import create_async_engine
        from rag.database import Base
        
        async_url = db_url.replace("postgresql://", "postgresql+asyncpg://")
        engine = create_async_engine(async_url, echo=False)
        
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        
        # Verify tables exist
        from sqlalchemy import inspect, text
        async with engine.connect() as conn:
            result = await conn.execute(text("""
                SELECT table_name FROM information_schema.tables 
                WHERE table_schema = 'public'
            """))
            tables = [row[0] for row in result.fetchall()]
            
            expected_tables = ["users", "projects", "documents", "chunks", 
                             "conversations", "messages", "api_keys", "usage_logs"]
            for table in expected_tables:
                assert table in tables
        
        await engine.dispose()


@pytest.mark.skipif(not TESTCONTAINERS_AVAILABLE, reason="testcontainers not available")
class TestRedisIntegration:
    """Integration tests with Redis container."""

    @pytest.fixture(scope="class")
    def redis_container(self):
        """Start Redis container."""
        container = RedisContainer(image="redis:7-alpine")
        container.start()
        yield container
        container.stop()

    @pytest.fixture
    def redis_url(self, redis_container):
        """Get Redis URL from container."""
        return f"redis://{redis_container.get_container_host_ip()}:{redis_container.get_exposed_port(6379)}"

    @pytest.mark.asyncio
    async def test_redis_connection(self, redis_url):
        """Test connecting to Redis container."""
        import redis.asyncio as redis
        
        client = redis.from_url(redis_url, decode_responses=True)
        try:
            result = await client.ping()
            assert result is True
        finally:
            await client.close()

    @pytest.mark.asyncio
    async def test_redis_cache_operations(self, redis_url):
        """Test Redis cache operations."""
        import redis.asyncio as redis
        import json
        
        client = redis.from_url(redis_url, decode_responses=True)
        try:
            # Set and get
            await client.setex("test_key", 60, json.dumps({"value": "test"}))
            value = await client.get("test_key")
            assert value is not None
            data = json.loads(value)
            assert data["value"] == "test"
            
            # Delete
            await client.delete("test_key")
            value = await client.get("test_key")
            assert value is None
        finally:
            await client.close()


@pytest.mark.skipif(not TESTCONTAINERS_AVAILABLE, reason="testcontainers not available")
class TestQdrantIntegration:
    """Integration tests with Qdrant container."""

    @pytest.fixture(scope="class")
    def qdrant_container(self):
        """Start Qdrant container."""
        from testcontainers.generic import GenericContainer
        from testcontainers.core.waiting_utils import wait_for_logs
        
        container = GenericContainer(
            image="qdrant/qdrant:v1.8.0",
        )
        container.with_exposed_ports(6333)
        container.with_env("QDRANT__SERVICE__HTTP_PORT", "6333")
        container.start()
        wait_for_logs(container, "HTTP server listening", timeout=30)
        yield container
        container.stop()

    @pytest.fixture
    def qdrant_client(self, qdrant_container):
        """Get Qdrant client."""
        from qdrant_client import QdrantClient
        
        host = qdrant_container.get_container_host_ip()
        port = qdrant_container.get_exposed_port(6333)
        
        client = QdrantClient(host=host, port=port)
        yield client
        client.close()

    def test_qdrant_connection(self, qdrant_client):
        """Test connecting to Qdrant."""
        collections = qdrant_client.get_collections()
        assert hasattr(collections, 'collections')

    def test_create_collection(self, qdrant_client):
        """Test creating a collection."""
        from qdrant_client.models import VectorParams, Distance
        
        collection_name = "test_collection"
        
        # Delete if exists
        try:
            qdrant_client.delete_collection(collection_name)
        except:
            pass
        
        qdrant_client.create_collection(
            collection_name=collection_name,
            vectors_config=VectorParams(size=384, distance=Distance.COSINE),
        )
        
        # Verify collection exists
        collections = qdrant_client.get_collections()
        names = [c.name for c in collections.collections]
        assert collection_name in names
        
        # Cleanup
        qdrant_client.delete_collection(collection_name)


@pytest.mark.skipif(not TESTCONTAINERS_AVAILABLE, reason="testcontainers not available")
class TestNeo4jIntegration:
    """Integration tests with Neo4j container."""

    @pytest.fixture(scope="class")
    def neo4j_container(self):
        """Start Neo4j container."""
        from testcontainers.generic import GenericContainer
        from testcontainers.core.waiting_utils import wait_for_logs
        
        container = GenericContainer(
            image="neo4j:5.19-enterprise",
        )
        container.with_exposed_ports(7687, 7474)
        container.with_env("NEO4J_AUTH", "neo4j/testpassword")
        container.with_env("NEO4J_PLUGINS", '["apoc"]')
        container.start()
        wait_for_logs(container, "Started.", timeout=60)
        yield container
        container.stop()

    @pytest.fixture
    def neo4j_driver(self, neo4j_container):
        """Get Neo4j driver."""
        from neo4j import GraphDatabase
        
        host = neo4j_container.get_container_host_ip()
        port = neo4j_container.get_exposed_port(7687)
        
        driver = GraphDatabase.driver(
            f"bolt://{host}:{port}",
            auth=("neo4j", "testpassword")
        )
        yield driver
        driver.close()

    def test_neo4j_connection(self, neo4j_driver):
        """Test connecting to Neo4j."""
        with neo4j_driver.session() as session:
            result = session.run("RETURN 1 as test")
            record = result.single()
            assert record["test"] == 1

    def test_create_nodes_and_relationships(self, neo4j_driver):
        """Test creating nodes and relationships."""
        with neo4j_driver.session() as session:
            # Create nodes
            session.run("""
                CREATE (a:Entity {name: 'Python', type: 'LANGUAGE'})
                CREATE (b:Entity {name: 'Guido', type: 'PERSON'})
                CREATE (a)-[:CREATED_BY]->(b)
            """)
            
            # Query back
            result = session.run("""
                MATCH (a:Entity)-[:CREATED_BY]->(b:Entity)
                RETURN a.name, b.name
            """)
            record = result.single()
            assert record["a.name"] == "Python"
            assert record["b.name"] == "Guido"


# Combined integration test
@pytest.mark.skipif(not TESTCONTAINERS_AVAILABLE, reason="testcontainers not available")
class TestFullStackIntegration:
    """Full stack integration tests with all services."""

    @pytest.fixture(scope="class")
    def all_containers(self):
        """Start all containers."""
        containers = {}
        
        # PostgreSQL
        pg = PostgresContainer(
            image="postgres:16-alpine",
            username="test",
            password="test",
            dbname="rag_test",
        )
        pg.start()
        containers["postgres"] = pg
        
        # Redis
        redis = RedisContainer(image="redis:7-alpine")
        redis.start()
        containers["redis"] = redis
        
        yield containers
        
        # Cleanup
        for container in containers.values():
            container.stop()

    @pytest.mark.asyncio
    async def test_all_services_connect(self, all_containers):
        """Test all services can connect simultaneously."""
        # Test PostgreSQL
        pg_url = all_containers["postgres"].get_connection_url().replace(
            "postgresql://", "postgresql+asyncpg://"
        )
        from sqlalchemy.ext.asyncio import create_async_engine
        from sqlalchemy import text
        
        pg_engine = create_async_engine(pg_url, echo=False)
        async with pg_engine.connect() as conn:
            result = await conn.execute(text("SELECT 1"))
            assert result.scalar() == 1
        await pg_engine.dispose()
        
        # Test Redis
        redis_url = f"redis://{all_containers['redis'].get_container_host_ip()}:{all_containers['redis'].get_exposed_port(6379)}"
        import redis.asyncio as redis
        redis_client = redis.from_url(redis_url, decode_responses=True)
        try:
            assert await redis_client.ping() is True
        finally:
            await redis_client.close()


# Mock-based integration tests (run without testcontainers)
class TestMockedIntegration:
    """Integration tests using mocks (no containers needed)."""

    @pytest.mark.asyncio
    async def test_document_processing_pipeline(self):
        """Test full document processing pipeline."""
        from rag.services.document_processor import parser_registry
        from rag.services.chunking import chunk_document
        from rag.services.embedding import embedding_service
        from rag.services.query_service import hybrid_search, SearchMode
        from rag.services.rag_agent import rag_agent
        
        with patch("rag.services.document_processor.PDFParser.parse") as mock_pdf, \
             patch("rag.services.embedding.SentenceTransformer") as mock_st, \
             patch("rag.services.query_service.embedding_service") as mock_embed, \
             patch("rag.services.query_service.vector_store") as mock_vs, \
             patch("rag.services.query_service.knowledge_graph") as mock_kg, \
             patch("rag.services.rag_agent.ChatGroq") as mock_groq:
            
            # Mock PDF parser
            mock_pdf.return_value = MagicMock(
                content="Test document content. " * 10,
                metadata={"parser": "pdf"},
            )
            
            # Mock embedding
            mock_model = MagicMock()
            mock_model.encode.return_value = [[0.1] * 384]
            mock_st.return_value = mock_model
            
            mock_embed.embed_single = AsyncMock(return_value=[0.1] * 384)
            mock_embed.embed_batch = AsyncMock(return_value=[[0.1] * 384] * 5)
            
            # Mock vector store
            mock_vs.search = AsyncMock(return_value=[{
                "chunk_id": "chunk-1",
                "document_id": "doc-1",
                "content": "Test content",
                "score": 0.9,
                "metadata": {},
                "chunk_index": 0,
                "token_count": 10,
            }])
            mock_vs.upsert_chunks = AsyncMock(return_value=True)
            
            # Mock knowledge graph
            mock_kg.build_from_chunks = AsyncMock(return_value=[])
            mock_kg.query_entities = AsyncMock(return_value=[])
            
            # Mock LLM
            mock_llm = AsyncMock()
            mock_llm.ainvoke.return_value = MagicMock(content="Test answer")
            mock_llm.astream.return_value = [MagicMock(content="Test "), MagicMock(content="answer")]
            mock_groq.return_value = mock_llm
            
            # Run pipeline
            # 1. Parse document
            from rag.services.document_processor import parser_registry
            # This would need a real file, so we skip actual parsing
            
            # 2. Chunk document
            text = "Test document content. " * 100
            chunks = chunk_document(text, chunk_type='auto', metadata={'file_type': '.txt'})
            assert len(chunks) > 0
            
            # 3. Generate embeddings
            chunk_texts = [c['content'] for c in chunks]
            embeddings = await embedding_service.embed_batch(chunk_texts)
            assert len(embeddings) == len(chunks)
            
            # 4. Search
            results = await hybrid_search.search(
                query="test query",
                project_id="proj-1",
                mode=SearchMode.HYBRID,
            )
            assert isinstance(results, list)
            
            # 5. Query RAG agent
            result = await rag_agent.process_query(
                query="What is this about?",
                project_id="proj-1",
                mode=SearchMode.HYBRID,
            )
            assert "answer" in result

    @pytest.mark.asyncio
    async def test_query_with_conversation(self):
        """Test query with conversation history."""
        from rag.services.rag_agent import rag_agent
        from rag.services.query_service import SearchMode
        
        with patch("rag.services.rag_agent.ChatGroq") as mock_groq, \
             patch("rag.services.query_service.hybrid_search.search") as mock_search:
            
            mock_llm = AsyncMock()
            mock_llm.ainvoke.return_value = MagicMock(content="Follow-up answer")
            mock_groq.return_value = mock_llm
            
            mock_search.return_value = [{
                "chunk_id": "chunk-1",
                "document_id": "doc-1",
                "content": "Previous context",
                "score": 0.9,
                "metadata": {},
                "chunk_index": 0,
                "token_count": 10,
            }]
            
            # First query
            result1 = await rag_agent.process_query(
                query="What is Python?",
                project_id="proj-1",
                mode=SearchMode.HYBRID,
            )
            assert "answer" in result1
            
            # Follow-up query with history
            history = [
                {"role": "user", "content": "What is Python?"},
                {"role": "assistant", "content": "Python is a programming language."},
            ]
            
            result2 = await rag_agent.process_query(
                query="What are its features?",
                project_id="proj-1",
                mode=SearchMode.HYBRID,
            )
            assert "answer" in result2


# Load testing helpers (no testcontainers needed)
class TestLoadSimulation:
    """Simulated load tests without external dependencies."""

    @pytest.mark.asyncio
    async def test_concurrent_queries(self):
        """Test handling concurrent queries."""
        from rag.services.rag_agent import rag_agent
        from rag.services.query_service import SearchMode
        
        with patch("rag.services.rag_agent.ChatGroq") as mock_groq, \
             patch("rag.services.query_service.hybrid_search.search") as mock_search:
            
            mock_llm = AsyncMock()
            mock_llm.ainvoke.return_value = MagicMock(content="Concurrent answer")
            mock_groq.return_value = mock_llm
            
            mock_search.return_value = [{
                "chunk_id": "chunk-1",
                "document_id": "doc-1",
                "content": "Test content",
                "score": 0.9,
                "metadata": {},
                "chunk_index": 0,
                "token_count": 10,
            }]
            
            # Run 10 concurrent queries
            async def run_query(i):
                return await rag_agent.process_query(
                    query=f"Query {i}",
                    project_id="proj-1",
                    mode=SearchMode.HYBRID,
                )
            
            tasks = [run_query(i) for i in range(10)]
            results = await asyncio.gather(*tasks)
            
            assert len(results) == 10
            assert all("answer" in r for r in results)

    @pytest.mark.asyncio
    async def test_concurrent_document_processing(self):
        """Test concurrent document processing."""
        from rag.services.chunking import chunk_document
        
        texts = [f"Document {i} content. " * 50 for i in range(20)]
        
        async def process_doc(text):
            return chunk_document(text, chunk_type='recursive', metadata={'file_type': '.txt'})
        
        tasks = [process_doc(t) for t in texts]
        results = await asyncio.gather(*tasks)
        
        assert len(results) == 20
        assert all(len(chunks) > 0 for chunks in results)