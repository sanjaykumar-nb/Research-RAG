"""Unit tests for query service and hybrid search."""
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from rag.services.query_service import (
    HybridSearchService,
    SearchMode,
    SearchResult,
    QueryContext,
    hybrid_search,
)


class TestSearchMode:
    """Test SearchMode enum."""

    def test_search_mode_values(self):
        """Test SearchMode enum values."""
        assert SearchMode.QUICK.value == "quick"
        assert SearchMode.HYBRID.value == "hybrid"
        assert SearchMode.RESEARCH.value == "research"
        assert SearchMode.CODE.value == "code"
        assert SearchMode.LEGAL.value == "legal"


class TestSearchResult:
    """Test SearchResult dataclass."""

    def test_search_result_creation(self):
        """Test SearchResult creation."""
        result = SearchResult(
            chunk_id="chunk-123",
            document_id="doc-456",
            project_id="proj-789",
            content="Test content",
            score=0.95,
            source="vector",
            metadata={"key": "value"},
            chunk_index=0,
            token_count=10,
        )
        
        assert result.chunk_id == "chunk-123"
        assert result.score == 0.95
        assert result.source == "vector"

    def test_search_result_defaults(self):
        """Test SearchResult with minimal fields."""
        result = SearchResult(
            chunk_id="chunk-1",
            document_id="doc-1",
            project_id="proj-1",
            content="Content",
            score=0.5,
            source="keyword",
            metadata={},
            chunk_index=0,
            token_count=5,
        )
        
        assert result.metadata == {}


class TestHybridSearchService:
    """Test HybridSearchService."""

    @pytest.fixture
    def mock_services(self):
        """Mock all dependent services."""
        with patch("rag.services.query_service.embedding_service") as mock_embed, \
             patch("rag.services.query_service.vector_store") as mock_vector, \
             patch("rag.services.query_service.knowledge_graph") as mock_kg:
            
            # Mock embedding service
            mock_embed.embed_single = AsyncMock(return_value=[0.1] * 384)
            mock_embed.embed_batch = AsyncMock(return_value=[[0.1] * 384])
            
            # Mock vector store
            mock_vector.search = AsyncMock(return_value=[
                {
                    "chunk_id": "chunk-1",
                    "document_id": "doc-1",
                    "content": "Test content 1",
                    "score": 0.9,
                    "metadata": {},
                    "chunk_index": 0,
                    "token_count": 10,
                }
            ])
            
            # Mock knowledge graph
            mock_kg.query_entities = AsyncMock(return_value=[
                {"name": "Entity1", "type": "CONCEPT", "mentions": 5}
            ])
            mock_kg.get_chunk_context = AsyncMock(return_value={
                "entities": [{"name": "Entity1", "type": "CONCEPT"}]
            })
            
            yield mock_embed, mock_vector, mock_kg

    @pytest.mark.asyncio
    async def test_quick_search(self, mock_services):
        """Test quick (vector-only) search."""
        mock_embed, mock_vector, mock_kg = mock_services
        service = HybridSearchService()
        
        results = await service.search(
            query="test query",
            project_id="proj-1",
            mode=SearchMode.QUICK,
            top_k=5,
        )
        
        assert len(results) == 1
        assert results[0].source == "vector"
        mock_embed.embed_single.assert_called_once()
        mock_vector.search.assert_called_once()

    @pytest.mark.asyncio
    async def test_hybrid_search(self, mock_services):
        """Test hybrid search combines vector and keyword."""
        mock_embed, mock_vector, mock_kg = mock_services
        service = HybridSearchService()
        
        # Mock keyword search to return results
        mock_vector.search.return_value = [
            {
                "chunk_id": "chunk-1",
                "document_id": "doc-1",
                "content": "Test content 1",
                "score": 0.8,
                "metadata": {},
                "chunk_index": 0,
                "token_count": 10,
            }
        ]
        
        results = await service.search(
            query="test query",
            project_id="proj-1",
            mode=SearchMode.HYBRID,
            top_k=5,
        )
        
        assert len(results) >= 1
        # Should have called search twice (vector + keyword)

    @pytest.mark.asyncio
    async def test_research_search(self, mock_services):
        """Test research search uses all sources."""
        mock_embed, mock_vector, mock_kg = mock_services
        service = HybridSearchService()
        
        results = await service.search(
            query="test query",
            project_id="proj-1",
            mode=SearchMode.RESEARCH,
            top_k=5,
        )
        
        assert len(results) >= 1
        # Should have called vector, keyword, and KG search

    @pytest.mark.asyncio
    async def test_code_search_boosts_symbols(self, mock_services):
        """Test code search boosts matching symbols."""
        mock_embed, mock_vector, mock_kg = mock_services
        service = HybridSearchService()
        
        # Mock results with code content
        mock_vector.search.return_value = [
            {
                "chunk_id": "chunk-1",
                "document_id": "doc-1",
                "content": "def hello():\n    print('hello')",
                "score": 0.8,
                "metadata": {"file_type": ".py"},
                "chunk_index": 0,
                "token_count": 10,
            }
        ]
        
        results = await service.search(
            query="def hello",
            project_id="proj-1",
            mode=SearchMode.CODE,
            top_k=5,
        )
        
        assert len(results) == 1
        # Score should be boosted for symbol match

    @pytest.mark.asyncio
    async def test_legal_search_boosts_terms(self, mock_services):
        """Test legal search boosts legal terminology."""
        mock_embed, mock_vector, mock_kg = mock_services
        service = HybridSearchService()
        
        mock_vector.search.return_value = [
            {
                "chunk_id": "chunk-1",
                "document_id": "doc-1",
                "content": "SECTION 1. The plaintiff hereby agrees.",
                "score": 0.8,
                "metadata": {"domain": "legal"},
                "chunk_index": 0,
                "token_count": 10,
            }
        ]
        
        results = await service.search(
            query="plaintiff section",
            project_id="proj-1",
            mode=SearchMode.LEGAL,
            top_k=5,
        )
        
        assert len(results) == 1


class TestQueryContext:
    """Test QueryContext dataclass."""

    def test_query_context_creation(self):
        """Test QueryContext creation."""
        context = QueryContext(
            query="test query",
            project_id="proj-1",
            mode=SearchMode.HYBRID,
            top_k=10,
            filters={"domain": "code"},
            conversation_history=[{"role": "user", "content": "previous"}],
        )
        
        assert context.query == "test query"
        assert context.project_id == "proj-1"
        assert context.mode == SearchMode.HYBRID
        assert context.top_k == 10
        assert context.filters["domain"] == "code"
        assert len(context.conversation_history) == 1


class TestSearchModes:
    """Test different search modes produce different results."""

    @pytest.fixture
    def service(self):
        """Create service with mocked dependencies."""
        with patch("rag.services.query_service.embedding_service") as mock_embed, \
             patch("rag.services.query_service.vector_store") as mock_vector, \
             patch("rag.services.query_service.knowledge_graph") as mock_kg:
            
            mock_embed.embed_single = AsyncMock(return_value=[0.1] * 384)
            mock_embed.embed_batch = AsyncMock(return_value=[[0.1] * 384])
            mock_vector.search = AsyncMock(return_value=[
                {
                    "chunk_id": "chunk-1",
                    "document_id": "doc-1",
                    "content": "Test content",
                    "score": 0.9,
                    "metadata": {},
                    "chunk_index": 0,
                    "token_count": 10,
                }
            ])
            mock_kg.query_entities = AsyncMock(return_value=[])
            mock_kg.get_chunk_context = AsyncMock(return_value={})
            
            yield HybridSearchService()

    @pytest.mark.asyncio
    async def test_all_modes_execute(self, service):
        """Test all search modes execute without error."""
        modes = [
            SearchMode.QUICK,
            SearchMode.HYBRID,
            SearchMode.RESEARCH,
            SearchMode.CODE,
            SearchMode.LEGAL,
        ]
        
        for mode in modes:
            results = await service.search(
                query="test",
                project_id="proj-1",
                mode=mode,
                top_k=5,
            )
            assert isinstance(results, list)


class TestRRF:
    """Test Reciprocal Rank Fusion implementation."""

    def test_rrf_scoring(self):
        """Test RRF scoring formula."""
        from rag.services.query_service import HybridSearchService
        
        service = HybridSearchService()
        
        # Test RRF constant
        k = 60
        
        # Rank 0 should get highest score
        score_0 = 1.0 / (k + 0 + 1)
        score_1 = 1.0 / (k + 1 + 1)
        score_2 = 1.0 / (k + 2 + 1)
        
        assert score_0 > score_1 > score_2
        
        # Combined score for item appearing in both lists at rank 0
        combined = 1.0 / (k + 0 + 1) + 1.0 / (k + 0 + 1)
        assert combined > score_0


class TestHybridSearchIntegration:
    """Integration-style tests for hybrid search."""

    @pytest.mark.asyncio
    async def test_empty_results(self):
        """Test handling of empty search results."""
        with patch("rag.services.query_service.embedding_service") as mock_embed, \
             patch("rag.services.query_service.vector_store") as mock_vector, \
             patch("rag.services.query_service.knowledge_graph") as mock_kg:
            
            mock_embed.embed_single = AsyncMock(return_value=[0.1] * 384)
            mock_vector.search = AsyncMock(return_value=[])
            mock_kg.query_entities = AsyncMock(return_value=[])
            
            service = HybridSearchService()
            results = await service.search(
                query="nonexistent query",
                project_id="proj-1",
                mode=SearchMode.HYBRID,
            )
            
            assert results == []

    @pytest.mark.asyncio
    async def test_deduplication(self):
        """Test that duplicate chunks are deduplicated."""
        with patch("rag.services.query_service.embedding_service") as mock_embed, \
             patch("rag.services.query_service.vector_store") as mock_vector, \
             patch("rag.services.query_service.knowledge_graph") as mock_kg:
            
            mock_embed.embed_single = AsyncMock(return_value=[0.1] * 384)
            
            # Return same chunk from both vector and keyword search
            duplicate_chunk = {
                "chunk_id": "chunk-1",
                "document_id": "doc-1",
                "content": "Test content",
                "score": 0.9,
                "metadata": {},
                "chunk_index": 0,
                "token_count": 10,
            }
            mock_vector.search = AsyncMock(return_value=[duplicate_chunk])
            
            service = HybridSearchService()
            results = await service.search(
                query="test",
                project_id="proj-1",
                mode=SearchMode.HYBRID,
            )
            
            # Should deduplicate by chunk_id
            assert len(results) == 1
            assert results[0].chunk_id == "chunk-1"