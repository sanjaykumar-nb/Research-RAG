"""Query Service with Hybrid Search (Vector + Keyword).

Two modes, both real: QUICK is vector-only, HYBRID fuses vector search with
Qdrant full-text matching via Reciprocal Rank Fusion. Earlier drafts also
offered research/code/legal modes that all silently fell back to the same
unranked-zero-vector no-op - dropped rather than kept as a fake promise.
"""
from typing import List, Dict, Any
from dataclasses import dataclass
from enum import Enum

import numpy as np
from qdrant_client.models import Filter, FieldCondition, MatchText

from ..services.embedding import embedding_service, vector_store


class SearchMode(str, Enum):
    """Search mode for query processing."""
    QUICK = "quick"    # Vector only
    HYBRID = "hybrid"  # Vector + keyword, fused with RRF


@dataclass
class SearchResult:
    """Single search result."""
    chunk_id: str
    document_id: str
    project_id: str
    content: str
    score: float
    source: str  # vector, keyword
    metadata: Dict[str, Any]
    chunk_index: int
    token_count: int


class HybridSearchService:
    """Hybrid search combining vector and keyword search."""

    def __init__(self):
        self.embedding_service = embedding_service
        self.vector_store = vector_store

    async def search(
        self,
        query: str,
        project_id: str,
        mode: SearchMode = SearchMode.HYBRID,
        top_k: int = 10,
        filters: Dict[str, Any] = None,
    ) -> List[SearchResult]:
        """Perform search based on mode."""
        filters = filters or {}

        if mode == SearchMode.QUICK:
            return await self._vector_search(query, project_id, top_k, filters)
        return await self._hybrid_search(query, project_id, top_k, filters)

    async def _vector_search(
        self,
        query: str,
        project_id: str,
        top_k: int,
        filters: Dict[str, Any],
    ) -> List[SearchResult]:
        """Pure vector similarity search."""
        query_embedding = await self.embedding_service.embed_single(query)
        results = await self.vector_store.search(
            project_id=project_id,
            query_vector=query_embedding,
            top_k=top_k,
            filter_dict=filters,
        )
        return [self._to_search_result(r, project_id, "vector") for r in results]

    async def _keyword_search(
        self,
        query: str,
        project_id: str,
        top_k: int,
        filters: Dict[str, Any],
    ) -> List[SearchResult]:
        """Full-text keyword search via Qdrant's text index on content.

        Qdrant's text match is a boolean filter (does this field contain
        these tokens), not a ranked relevance score the way vector cosine
        similarity is - there's no BM25 here. Results come back in storage
        order, not best-match-first. RRF fusion in _hybrid_search only
        consumes rank position, so this still contributes real recall (exact
        terms a paraphrasing embedding might miss) even though its ordering
        is weak. A dedicated full-text engine would rank better; out of
        scope for this MVP.
        """
        query_filter = self.vector_store.build_filter(project_id, filters)
        query_filter.must.append(FieldCondition(key="content", match=MatchText(text=query)))

        try:
            await self.vector_store.ensure_collection()
            points, _ = self.vector_store.client.scroll(
                collection_name=self.vector_store.collection_name,
                scroll_filter=query_filter,
                limit=top_k,
                with_payload=True,
            )
        except Exception as e:
            print(f"Keyword search error: {e}")
            points = []

        results = []
        for p in points:
            payload = p.payload or {}
            results.append(SearchResult(
                chunk_id=payload.get("chunk_id", str(p.id)),
                document_id=payload.get("document_id", ""),
                project_id=project_id,
                content=payload.get("content", ""),
                score=1.0,  # unranked match; RRF uses rank position, not this value
                source="keyword",
                metadata=payload.get("metadata", {}),
                chunk_index=payload.get("chunk_index", 0),
                token_count=payload.get("token_count", 0),
            ))
        return results

    async def _hybrid_search(
        self,
        query: str,
        project_id: str,
        top_k: int,
        filters: Dict[str, Any],
    ) -> List[SearchResult]:
        """Combine vector and keyword search with Reciprocal Rank Fusion."""
        vector_results = await self._vector_search(query, project_id, top_k, filters)
        keyword_results = await self._keyword_search(query, project_id, top_k, filters)

        k = 60  # RRF constant
        scores: Dict[str, float] = {}

        for rank, result in enumerate(vector_results):
            scores[result.chunk_id] = scores.get(result.chunk_id, 0) + 1.0 / (k + rank + 1)
        for rank, result in enumerate(keyword_results):
            scores[result.chunk_id] = scores.get(result.chunk_id, 0) + 1.0 / (k + rank + 1)

        all_results = {r.chunk_id: r for r in vector_results + keyword_results}
        sorted_results = sorted(all_results.values(), key=lambda r: scores.get(r.chunk_id, 0), reverse=True)

        for r in sorted_results:
            r.score = scores.get(r.chunk_id, 0)

        return sorted_results[:top_k]

    def _to_search_result(self, r, project_id: str, source: str) -> SearchResult:
        payload = r.payload or {}
        return SearchResult(
            chunk_id=payload.get("chunk_id", str(r.id)),
            document_id=payload.get("document_id", ""),
            project_id=project_id,
            content=payload.get("content", ""),
            score=r.score,
            source=source,
            metadata=payload.get("metadata", {}),
            chunk_index=payload.get("chunk_index", 0),
            token_count=payload.get("token_count", 0),
        )


# Singleton instance
hybrid_search = HybridSearchService()
