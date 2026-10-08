"""Streaming responses for real-time token output."""
import json
from typing import AsyncGenerator, Dict, Any, Optional
from dataclasses import dataclass
from datetime import datetime

from fastapi.responses import StreamingResponse

from ..config import settings
from ..services.rag_agent import (
    rag_agent, build_context, format_citations, get_system_prompt,
    verify_grounding, web_search, MIN_LOCAL_RESULTS_BEFORE_WEB_FALLBACK,
)
from ..services.query_service import hybrid_search, SearchMode
from ..services.logging import get_logger


logger = get_logger(__name__)


@dataclass
class StreamEvent:
    """Event in the streaming response."""
    type: str  # start, token, citation, complete, error
    data: Dict[str, Any]
    timestamp: str = None

    def __post_init__(self):
        if self.timestamp is None:
            self.timestamp = datetime.utcnow().isoformat() + "Z"

    def to_sse(self) -> str:
        """Convert to Server-Sent Events format."""
        return f"data: {json.dumps({'type': self.type, 'data': self.data, 'timestamp': self.timestamp})}\n\n"


class StreamingRAGAgent:
    """RAG Agent with streaming support."""

    def __init__(self):
        self.rag_agent = rag_agent
        self.hybrid_search = hybrid_search

    async def stream_query(
        self,
        query: str,
        project_id: str,
        conversation_id: Optional[str] = None,
        mode: SearchMode = SearchMode.HYBRID,
        top_k: int = 10,
        on_complete: Optional[Any] = None,
    ) -> AsyncGenerator[str, None]:
        """Stream query processing with real-time tokens.

        `on_complete`, if given, is an async callable invoked with the final
        result dict (answer/citations/tokens_used/latency_ms) once the stream
        finishes successfully - used to log usage for quota tracking, which
        can't happen until token counts are known.
        """
        start = datetime.utcnow()

        yield StreamEvent(
            type="start",
            data={
                "query": query,
                "project_id": project_id,
                "mode": mode.value,
                "conversation_id": conversation_id,
            }
        ).to_sse()

        try:
            yield StreamEvent(
                type="search_start",
                data={"message": "Searching for relevant documents..."}
            ).to_sse()

            search_results = await self.hybrid_search.search(
                query=query,
                project_id=project_id,
                mode=mode,
                top_k=top_k,
            )

            yield StreamEvent(
                type="search_complete",
                data={
                    "results_count": len(search_results),
                    "sources": list(set(r.source for r in search_results)),
                }
            ).to_sse()

            web_results = []
            if len(search_results) < MIN_LOCAL_RESULTS_BEFORE_WEB_FALLBACK:
                yield StreamEvent(
                    type="web_search_start",
                    data={"message": "Local documents are thin - checking the web..."}
                ).to_sse()
                web_results = await web_search(query)
                yield StreamEvent(
                    type="web_search_complete",
                    data={"results_count": len(web_results)}
                ).to_sse()

            if not search_results and not web_results:
                empty_result = {
                    "answer": "I couldn't find any relevant documents to answer your question.",
                    "citations": [],
                    "tokens_used": 0,
                    "latency_ms": int((datetime.utcnow() - start).total_seconds() * 1000),
                    "search_results_count": 0,
                }
                yield StreamEvent(type="complete", data=empty_result).to_sse()
                if on_complete:
                    await on_complete(empty_result)
                return

            yield StreamEvent(
                type="context_generation",
                data={"message": "Building context from search results..."}
            ).to_sse()

            context = build_context(search_results, web_results)

            yield StreamEvent(
                type="generation_start",
                data={"message": "Generating answer..."}
            ).to_sse()

            full_answer = ""
            token_count = 0

            stream = await self.rag_agent.client.chat.completions.create(
                model=settings.GROQ_MODEL_PRIMARY,
                temperature=settings.GROQ_TEMPERATURE,
                messages=[
                    {"role": "system", "content": get_system_prompt(mode)},
                    {"role": "user", "content": f"Context:\n{context}\n\nQuestion: {query}"},
                ],
                stream=True,
            )

            async for chunk in stream:
                delta = chunk.choices[0].delta.content if chunk.choices else None
                if delta:
                    full_answer += delta
                    token_count += 1
                    yield StreamEvent(
                        type="token",
                        data={"token": delta, "accumulated": full_answer}
                    ).to_sse()

            grounded_answer, _grounding_score = verify_grounding(full_answer, search_results, web_results)
            if grounded_answer != full_answer:
                # Grounding appended a disclaimer after the stream finished -
                # send it as one more token so the UI's running text picks it
                # up instead of silently disagreeing with what it displayed.
                suffix = grounded_answer[len(full_answer):]
                yield StreamEvent(type="token", data={"token": suffix, "accumulated": grounded_answer}).to_sse()
                full_answer = grounded_answer

            citations = format_citations(search_results, web_results)

            yield StreamEvent(
                type="citations",
                data={"citations": citations}
            ).to_sse()

            final_result = {
                "answer": full_answer,
                "citations": citations,
                "tokens_used": token_count,
                "latency_ms": int((datetime.utcnow() - start).total_seconds() * 1000),
                "search_results_count": len(search_results) + len(web_results),
            }
            yield StreamEvent(type="complete", data=final_result).to_sse()
            if on_complete:
                await on_complete(final_result)

        except Exception as e:
            logger.error(f"Streaming query failed: {e}")
            yield StreamEvent(
                type="error",
                data={"error": str(e), "message": "An error occurred during query processing"}
            ).to_sse()


# Global streaming agent
streaming_agent = StreamingRAGAgent()


async def create_streaming_response(
    query: str,
    project_id: str,
    conversation_id: Optional[str] = None,
    mode: SearchMode = SearchMode.HYBRID,
    top_k: int = 10,
    on_complete: Optional[Any] = None,
) -> StreamingResponse:
    """Create a StreamingResponse for the query."""

    async def event_generator():
        async for event in streaming_agent.stream_query(
            query=query,
            project_id=project_id,
            conversation_id=conversation_id,
            mode=mode,
            top_k=top_k,
            on_complete=on_complete,
        ):
            yield event

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",  # Disable nginx buffering
        }
    )
