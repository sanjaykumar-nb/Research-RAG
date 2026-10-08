"""Embedding Service: hosted embeddings (Hugging Face Inference API) + Qdrant.

Uses a single shared Qdrant collection for all projects, isolated by a
`project_id` payload filter that is applied on every read and write - not
one collection per project. Qdrant Cloud's free tier is a single ~1GB node;
per-project collections would exhaust it after a handful of projects, and
more importantly every query below enforces the project_id filter itself
(rather than relying on collection boundaries), so cross-tenant isolation
holds even if a caller forgets to pass one.
"""
import asyncio
import uuid
from datetime import datetime, timezone
from typing import List, Dict, Optional, Any
from dataclasses import dataclass

import httpx
import numpy as np
from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance, VectorParams, PointStruct, Filter, FieldCondition, MatchValue, MatchAny,
    SearchParams, HnswConfigDiff, TextIndexParams, TokenizerType
)

from ..config import settings


@dataclass
class VectorPoint:
    """Vector point for Qdrant."""
    id: str
    vector: List[float]
    payload: dict


@dataclass
class SearchResult:
    """Search result from vector store."""
    id: str
    score: float
    payload: dict


class HFEmbeddingClient:
    """Generates embeddings via the Hugging Face Inference API.

    Cold requests to a model that isn't currently loaded on HF's side return
    HTTP 503 with an estimated_time; wait_for_model asks HF to hold the
    request open for that warmup instead of failing immediately, and the
    retry loop below is a backstop for when that still isn't enough.
    """

    def __init__(self, model_name: str = None, token: str = None):
        self.model_name = model_name or settings.EMBEDDING_MODEL
        self.token = token or settings.HF_API_TOKEN
        self._url = f"https://api-inference.huggingface.co/models/{self.model_name}"
        self._client = httpx.AsyncClient(timeout=60.0)
        self._dimension: Optional[int] = None

    async def embed(self, texts: List[str], batch_size: int = None) -> np.ndarray:
        """Generate embeddings for a list of texts."""
        if not self.token:
            raise ValueError("HF_API_TOKEN is not configured")
        if not texts:
            return np.empty((0, 0), dtype=np.float32)

        batch_size = batch_size or settings.EMBEDDING_BATCH_SIZE
        vectors: List[List[float]] = []
        for i in range(0, len(texts), batch_size):
            batch = texts[i:i + batch_size]
            vectors.extend(await self._embed_batch(batch))

        arr = np.array(vectors, dtype=np.float32)
        if arr.ndim == 2 and arr.shape[0] > 0:
            self._dimension = arr.shape[1]
        return arr

    async def embed_single(self, text: str) -> np.ndarray:
        """Generate an embedding for a single text."""
        result = await self.embed([text])
        return result[0]

    async def _embed_batch(self, batch: List[str], max_retries: int = 4) -> List[List[float]]:
        headers = {"Authorization": f"Bearer {self.token}"}
        payload = {"inputs": batch, "options": {"wait_for_model": True}}

        last_error: Optional[Exception] = None
        for attempt in range(max_retries):
            try:
                response = await self._client.post(self._url, headers=headers, json=payload)
                if response.status_code == 503:
                    wait = 5
                    try:
                        wait = min(response.json().get("estimated_time", 5), 20)
                    except Exception:
                        pass
                    await asyncio.sleep(wait)
                    continue
                response.raise_for_status()
                return response.json()
            except httpx.HTTPStatusError as e:
                last_error = e
                await asyncio.sleep(2 ** attempt)
            except httpx.RequestError as e:
                last_error = e
                await asyncio.sleep(2 ** attempt)

        raise RuntimeError(f"HF embedding request failed after {max_retries} retries: {last_error}")


# Global embedding client instance
embedding_model = HFEmbeddingClient()


class VectorStore:
    """Qdrant Vector Store: one shared collection, project_id-filtered."""

    def __init__(self):
        self.client = QdrantClient(
            url=settings.QDRANT_URL,
            api_key=settings.QDRANT_API_KEY,
            timeout=30.0,
        )
        self.collection_name = settings.QDRANT_COLLECTION_NAME
        self.vector_size = settings.QDRANT_VECTOR_SIZE
        self._collection_ready = False

    async def ensure_collection(self) -> bool:
        """Ensure the shared collection exists. Safe to call repeatedly."""
        if self._collection_ready:
            return True

        try:
            collections = self.client.get_collections()
            existing = [c.name for c in collections.collections]

            if self.collection_name not in existing:
                self.client.create_collection(
                    collection_name=self.collection_name,
                    vectors_config=VectorParams(
                        size=self.vector_size,
                        distance=Distance.COSINE,
                        hnsw_config=HnswConfigDiff(
                            m=settings.FAISS_HNSW_M,
                            ef_construct=settings.FAISS_EF_CONSTRUCTION
                        ),
                        on_disk=True
                    )
                )
                for field_name, field_schema in [
                    ("project_id", "keyword"),
                    ("document_id", "keyword"),
                    ("chunk_index", "integer"),
                ]:
                    self.client.create_payload_index(
                        collection_name=self.collection_name,
                        field_name=field_name,
                        field_schema=field_schema,
                    )
                # Text index backing HYBRID mode's keyword search
                # (query_service.py's _keyword_search).
                self.client.create_payload_index(
                    collection_name=self.collection_name,
                    field_name="content",
                    field_schema=TextIndexParams(
                        type="text",
                        tokenizer=TokenizerType.WORD,
                        lowercase=True,
                    ),
                )

            self._collection_ready = True
            return True
        except Exception as e:
            print(f"Error ensuring collection: {e}")
            return False

    def build_filter(self, project_id: str, filter_dict: Optional[dict]) -> Filter:
        """Build a Qdrant filter that always scopes to the given project,
        merged with any caller-supplied conditions. project_id is never
        optional here - this is the tenant-isolation boundary."""
        conditions = [FieldCondition(key="project_id", match=MatchValue(value=project_id))]

        for key, value in (filter_dict or {}).items():
            if key == "project_id":
                continue  # already enforced above; ignore any caller override
            if isinstance(value, bool) or isinstance(value, (str, int, float)):
                conditions.append(FieldCondition(key=key, match=MatchValue(value=value)))
            elif isinstance(value, list) and value and all(isinstance(v, (str, int, float)) for v in value):
                conditions.append(FieldCondition(key=key, match=MatchAny(any=value)))
            # Anything else (unsupported filter shape) is silently skipped
            # rather than raising - a malformed filter should never crash a
            # search, only fail to narrow it.

        return Filter(must=conditions)

    async def upsert_chunks(
        self,
        project_id: str,
        chunks_data: List[dict],
        embeddings: np.ndarray
    ) -> bool:
        """Upsert chunks with embeddings into the shared collection."""
        await self.ensure_collection()

        points = []
        for chunk_data, embedding in zip(chunks_data, embeddings):
            # Reuse the caller's chunk id (the Postgres Chunk.id) as the
            # Qdrant point id when given, so a hit can be traced back to its
            # database row; otherwise mint one and store it in the payload
            # too, since payload is the only thing callers get back.
            point_id = str(chunk_data['id']) if chunk_data.get('id') else uuid.uuid4().hex
            payload = {
                'chunk_id': point_id,
                'project_id': project_id,
                'document_id': chunk_data.get('document_id', ''),
                'chunk_index': chunk_data.get('chunk_index', 0),
                'content': chunk_data.get('content', '')[:1000],  # Truncate for payload
                'token_count': chunk_data.get('token_count', 0),
                'metadata': chunk_data.get('metadata', {}),
                'created_at': datetime.now(timezone.utc).isoformat(),
            }
            points.append(PointStruct(
                id=point_id,
                vector=embedding.tolist(),
                payload=payload,
            ))

        try:
            batch_size = 100
            for i in range(0, len(points), batch_size):
                self.client.upsert(
                    collection_name=self.collection_name,
                    points=points[i:i + batch_size],
                    wait=True,
                )
            return True
        except Exception as e:
            print(f"Error upserting chunks: {e}")
            return False

    async def search(
        self,
        project_id: str,
        query_vector: np.ndarray,
        top_k: int = 10,
        filter_dict: Optional[dict] = None
    ) -> List[SearchResult]:
        """Search for similar vectors within a single project."""
        await self.ensure_collection()
        query_filter = self.build_filter(project_id, filter_dict)

        try:
            response = self.client.query_points(
                collection_name=self.collection_name,
                query=query_vector.tolist(),
                limit=top_k,
                query_filter=query_filter,
                with_payload=True,
                with_vectors=False,
                search_params=SearchParams(
                    hnsw_ef=settings.FAISS_EF_SEARCH,
                    exact=False
                )
            )
            return [SearchResult(id=hit.id, score=hit.score, payload=hit.payload) for hit in response.points]
        except Exception as e:
            print(f"Search error: {e}")
            return []

    async def delete_document_chunks(self, project_id: str, document_id: str) -> bool:
        """Delete all chunks for a document, scoped to its project."""
        # Deleting from a collection that doesn't exist yet is a no-op, not an
        # error - ingestion clears prior vectors before the first ever upsert.
        if not await self.ensure_collection():
            return False
        try:
            self.client.delete(
                collection_name=self.collection_name,
                points_selector=Filter(
                    must=[
                        FieldCondition(key="project_id", match=MatchValue(value=project_id)),
                        FieldCondition(key="document_id", match=MatchValue(value=document_id)),
                    ]
                ),
                wait=True,
            )
            return True
        except Exception as e:
            print(f"Error deleting document chunks: {e}")
            return False

    async def count_project_chunks(self, project_id: str) -> int:
        """Count indexed chunks for a project."""
        try:
            result = self.client.count(
                collection_name=self.collection_name,
                count_filter=Filter(must=[FieldCondition(key="project_id", match=MatchValue(value=project_id))]),
                exact=False,
            )
            return result.count
        except Exception:
            return 0


# Global vector store instance (shared - EmbeddingService reuses this rather
# than opening a second Qdrant client)
vector_store = VectorStore()


class EmbeddingService:
    """High-level embedding service wrapping the embedding client and vector store."""

    def __init__(self):
        self.embedding_model = embedding_model
        self.vector_store = vector_store

    async def embed_batch(self, texts: List[str], batch_size: int = None) -> np.ndarray:
        """Generate embeddings for a batch of texts."""
        return await embedding_model.embed(texts, batch_size=batch_size)

    async def embed_single(self, text: str) -> np.ndarray:
        """Generate embedding for single text."""
        return await embedding_model.embed_single(text)

    async def index_chunks(self, project_id: str, chunks_data: List[dict]) -> bool:
        """Embed and index chunks in the vector store."""
        try:
            chunk_texts = [c['content'] for c in chunks_data]
            embeddings = await self.embed_batch(chunk_texts)
            return await self.vector_store.upsert_chunks(project_id, chunks_data, embeddings)
        except Exception as e:
            print(f"Error indexing chunks: {e}")
            return False

    async def search(
        self,
        project_id: str,
        query: str,
        top_k: int = 10,
        filter_dict: dict = None
    ) -> List[dict]:
        """Vector search over a project's chunks."""
        query_embedding = await self.embed_single(query)

        vector_results = await self.vector_store.search(
            project_id=project_id,
            query_vector=query_embedding,
            top_k=top_k,
            filter_dict=filter_dict
        )

        return [
            {
                'type': 'vector',
                'score': vr.score,
                'content': vr.payload.get('content', ''),
                'metadata': vr.payload
            }
            for vr in vector_results
        ]


embedding_service = EmbeddingService()
