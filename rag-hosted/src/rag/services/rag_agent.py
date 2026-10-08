"""RAG query pipeline: search -> web fallback -> build context -> generate
-> verify grounding -> cite.

Deliberately a plain linear function, not a graph/state-machine framework —
these steps run in a fixed order and don't need one, and it keeps the
dependency footprint (and the debugging story) small.
"""
import asyncio
from typing import Dict, Any, List, Optional
from datetime import datetime

from groq import AsyncGroq

from ..config import settings
from ..services.query_service import hybrid_search, SearchMode, SearchResult
from ..services.logging import get_logger

logger = get_logger(__name__)


SYSTEM_PROMPT = """You are a helpful AI assistant that answers questions using ONLY the provided context.

Rules:
1. Only use information from the provided context - do not use outside knowledge
2. If the context doesn't contain enough information, say so plainly rather than guessing
3. Cite sources using [Source X] format for every factual claim
4. Be concise but thorough
5. Context may include both [LOCAL] sources (the user's own documents) and [WEB] sources
   (live web search, only added when local documents don't cover the question). Prefer
   LOCAL sources when they answer the question; use WEB sources to fill gaps or for
   time-sensitive information. If they conflict, say so explicitly."""

# A local search this thin can't ground an answer on its own - this is also
# the desktop app's threshold for the same tradeoff.
MIN_LOCAL_RESULTS_BEFORE_WEB_FALLBACK = 2

# Below this fraction of the answer's meaningful words appearing anywhere in
# the context, the answer is flagged as likely extending beyond its sources.
GROUNDING_DISCLAIMER_THRESHOLD = 0.3

_STOP_WORDS = {
    'the', 'a', 'an', 'is', 'are', 'was', 'were', 'be', 'been', 'being',
    'have', 'has', 'had', 'do', 'does', 'did', 'will', 'would', 'could',
    'should', 'may', 'might', 'must', 'shall', 'can', 'to', 'of', 'in',
    'for', 'on', 'with', 'at', 'by', 'from', 'as', 'into', 'through',
    'and', 'but', 'or', 'if', 'because', 'while', 'this', 'that', 'it',
    'its', 'i', 'you', 'he', 'she', 'we', 'they', 'them', 'their', 'our',
}


def get_system_prompt(mode: SearchMode) -> str:
    """Get the system prompt. Both search modes share one prompt - they
    differ in retrieval strategy, not in how the answer should be written."""
    return SYSTEM_PROMPT


def build_context(results: List[SearchResult], web_results: Optional[List[dict]] = None, limit: int = 8) -> str:
    """Render local and (optionally) web results into a citable context block."""
    sections = []

    if results:
        parts = []
        for i, r in enumerate(results[:limit]):
            doc_ref = f" (Doc: {r.document_id[:8]}, Chunk: {r.chunk_index})" if r.document_id else ""
            parts.append(
                f"--- Result {i + 1} [LOCAL/{r.source}]{doc_ref} (Score: {r.score:.3f}) ---\n{r.content}"
            )
        sections.append("\n\n".join(parts))

    if web_results:
        parts = []
        for i, w in enumerate(web_results):
            parts.append(f"--- Web Result {i + 1} [WEB] {w.get('title', '')} ({w.get('url', '')}) ---\n{w.get('content', '')}")
        sections.append("\n\n".join(parts))

    return "\n\n".join(sections) if sections else "No relevant documents found."


def format_citations(results: List[SearchResult], web_results: Optional[List[dict]] = None, limit: int = 5) -> List[Dict[str, Any]]:
    """Format the top local and web results as citations."""
    citations = []
    for i, r in enumerate(results[:limit]):
        citations.append({
            "index": i + 1,
            "chunk_id": r.chunk_id,
            "document_id": r.document_id,
            "chunk_index": r.chunk_index,
            "score": r.score,
            "source": r.source,
            "preview": r.content[:200] + "..." if len(r.content) > 200 else r.content,
        })

    offset = len(citations)
    for i, w in enumerate(web_results or []):
        citations.append({
            "index": offset + i + 1,
            "chunk_id": None,
            "document_id": None,
            "chunk_index": None,
            "score": None,
            "source": "web",
            "title": w.get("title", ""),
            "url": w.get("url", ""),
            "preview": (w.get("content", "")[:200] + "...") if len(w.get("content", "")) > 200 else w.get("content", ""),
        })

    return citations


def verify_grounding(answer: str, local_results: List[SearchResult], web_results: List[dict]) -> tuple[str, float]:
    """Cheap grounding check: what fraction of the answer's meaningful words
    also appear somewhere in the context it was supposedly drawn from.

    Not semantic entailment - just word overlap - but it catches the common
    failure mode (the model answering from general knowledge instead of the
    supplied context) cheaply enough to run on every query. Ported from the
    same technique in the desktop app's engine.py.
    """
    if not answer or (not local_results and not web_results):
        return answer, 0.0

    context_text = " ".join(r.content.lower() for r in local_results)
    context_text += " " + " ".join((w.get("content") or "").lower() for w in web_results)
    context_words = set(context_text.split())

    answer_meaningful = set(answer.lower().split()) - _STOP_WORDS
    if not answer_meaningful:
        return answer, 0.5

    overlap = len(answer_meaningful & context_words)
    grounding_score = min(1.0, overlap / len(answer_meaningful))

    if grounding_score < GROUNDING_DISCLAIMER_THRESHOLD and (local_results or web_results):
        disclaimer = "\n\n*Note: Some information in this response may extend beyond the provided sources.*"
        if disclaimer not in answer:
            answer += disclaimer

    return answer, grounding_score


async def web_search(query: str, max_results: int = None) -> List[Dict[str, str]]:
    """Search the web via Tavily. Returns [] if not configured or on error -
    web search is a fallback, never something a query should hard-fail on."""
    if not settings.TAVILY_API_KEY:
        return []

    try:
        from tavily import TavilyClient
        client = TavilyClient(api_key=settings.TAVILY_API_KEY)
        # tavily-python's client is sync; keep it off the event loop.
        response = await asyncio.to_thread(
            client.search,
            query,
            max_results=max_results or settings.TAVILY_MAX_RESULTS,
            search_depth=settings.TAVILY_SEARCH_DEPTH,
        )
        return [
            {"title": r.get("title", ""), "url": r.get("url", ""), "content": r.get("content", "")}
            for r in response.get("results", [])
        ]
    except Exception as e:
        logger.warning(f"Web search failed: {e}")
        return []


class RAGAgent:
    """Linear RAG pipeline backed directly by the Groq API."""

    def __init__(self):
        self._client: Optional[AsyncGroq] = None

    @property
    def client(self) -> AsyncGroq:
        """Lazily create the Groq client so a missing key degrades a health
        check instead of crashing the process at import time."""
        if self._client is None:
            if not settings.GROQ_API_KEY:
                raise ValueError("GROQ_API_KEY is not configured")
            self._client = AsyncGroq(api_key=settings.GROQ_API_KEY)
        return self._client

    async def process_query(
        self,
        query: str,
        project_id: str,
        conversation_id: Optional[str] = None,
        mode: SearchMode = SearchMode.HYBRID,
        top_k: int = 10,
    ) -> Dict[str, Any]:
        """Run the search -> generate -> verify -> cite pipeline for one query."""
        start = datetime.utcnow()

        try:
            search_results = await hybrid_search.search(
                query=query,
                project_id=project_id,
                mode=mode,
                top_k=top_k,
            )
        except Exception as e:
            return {
                "answer": f"Search failed: {e}",
                "citations": [],
                "tokens_used": 0,
                "latency_ms": 0,
                "search_results_count": 0,
                "error": str(e),
            }

        web_results: List[dict] = []
        if len(search_results) < MIN_LOCAL_RESULTS_BEFORE_WEB_FALLBACK:
            web_results = await web_search(query)

        if not search_results and not web_results:
            return {
                "answer": "I couldn't find any relevant documents to answer your question.",
                "citations": [],
                "tokens_used": 0,
                "latency_ms": int((datetime.utcnow() - start).total_seconds() * 1000),
                "search_results_count": 0,
                "error": None,
            }

        context = build_context(search_results, web_results)

        try:
            response = await self.client.chat.completions.create(
                model=settings.GROQ_MODEL_PRIMARY,
                temperature=settings.GROQ_TEMPERATURE,
                max_tokens=settings.GROQ_MAX_TOKENS,
                messages=[
                    {"role": "system", "content": get_system_prompt(mode)},
                    {"role": "user", "content": f"Context:\n{context}\n\nQuestion: {query}"},
                ],
            )
            answer = response.choices[0].message.content
            tokens_used = response.usage.total_tokens if response.usage else 0
        except Exception as e:
            return {
                "answer": f"Error generating answer: {e}",
                "citations": [],
                "tokens_used": 0,
                "latency_ms": int((datetime.utcnow() - start).total_seconds() * 1000),
                "search_results_count": len(search_results),
                "error": str(e),
            }

        answer, _grounding_score = verify_grounding(answer, search_results, web_results)

        return {
            "answer": answer,
            "citations": format_citations(search_results, web_results),
            "tokens_used": tokens_used,
            "latency_ms": int((datetime.utcnow() - start).total_seconds() * 1000),
            "search_results_count": len(search_results) + len(web_results),
            "error": None,
        }


# Singleton instance
rag_agent = RAGAgent()
