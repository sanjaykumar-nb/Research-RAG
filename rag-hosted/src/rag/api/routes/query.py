"""Query API Routes."""
import uuid
from typing import Optional, List
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status, Query, Body
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc
from pydantic import BaseModel, Field

from ...config import settings
from ...database import get_db
from ...models.orm_models import User, Project, ProjectMember, ProjectRole, Conversation, Message, QueryMode
from ...security import get_current_user, get_current_project
from ...services.query_service import hybrid_search, SearchMode, SearchResult
from ...services.rag_agent import rag_agent
from ...services.streaming import create_streaming_response, StreamingRAGAgent
from ...services.usage import enforce_daily_query_quota, log_usage
from ...exceptions import NotFoundError, ValidationError, AuthorizationError


router = APIRouter(prefix="/query", tags=["Query"])


# Request/Response Models
class QueryRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=5000, description="The question to ask")
    project_id: uuid.UUID = Field(..., description="Project ID to query")
    mode: QueryMode = Field(default=QueryMode.QUICK, description="Search mode")
    conversation_id: Optional[uuid.UUID] = Field(default=None, description="Continue existing conversation")
    top_k: int = Field(default=10, ge=1, le=50, description="Number of results to retrieve")
    filters: dict = Field(default_factory=dict, description="Additional filters")


class QueryResponse(BaseModel):
    answer: str
    citations: List[dict]
    tokens_used: int
    latency_ms: int
    search_results_count: int
    conversation_id: uuid.UUID
    message_id: uuid.UUID
    error: Optional[str] = None


class ConversationCreate(BaseModel):
    project_id: uuid.UUID
    title: str = Field(..., min_length=1, max_length=500)
    mode: QueryMode = Field(default=QueryMode.QUICK)


class ConversationResponse(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    title: str
    mode: QueryMode
    created_at: datetime
    updated_at: datetime
    message_count: int


class MessageResponse(BaseModel):
    id: uuid.UUID
    conversation_id: uuid.UUID
    role: str
    content: str
    citations: List[dict]
    tokens_used: int
    latency_ms: int
    model_used: Optional[str]
    created_at: datetime


class ConversationListResponse(BaseModel):
    conversations: List[ConversationResponse]
    total: int


@router.post("", response_model=QueryResponse)
async def query(
    request: QueryRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Process a query using RAG pipeline."""
    # Verify project access
    project_result = await db.execute(
        select(Project).where(Project.id == request.project_id)
    )
    project = project_result.scalar_one_or_none()
    
    if not project:
        raise NotFoundError("Project", str(request.project_id))
    
    # Check membership
    member_result = await db.execute(
        select(ProjectMember).where(
            ProjectMember.project_id == request.project_id,
            ProjectMember.user_id == current_user.id
        )
    )
    member = member_result.scalar_one_or_none()
    
    if not member and project.owner_id != current_user.id:
        raise AuthorizationError("Not a member of this project")

    await enforce_daily_query_quota(db, current_user)

    # Get or create conversation
    conversation = None
    if request.conversation_id:
        conv_result = await db.execute(
            select(Conversation).where(
                Conversation.id == request.conversation_id,
                Conversation.project_id == request.project_id
            )
        )
        conversation = conv_result.scalar_one_or_none()
        if not conversation:
            raise NotFoundError("Conversation", str(request.conversation_id))
    else:
        # Create new conversation
        conversation = Conversation(
            id=uuid.uuid4(),
            project_id=request.project_id,
            user_id=current_user.id,
            title=request.query[:100] + ("..." if len(request.query) > 100 else ""),
            mode=request.mode,
        )
        db.add(conversation)
        await db.flush()
    
    # Convert QueryMode to SearchMode
    # QueryMode (persisted on Conversation/Message) and SearchMode (query
    # execution) share the same two values, so this is a direct pass-through.
    search_mode = SearchMode(request.mode.value)
    
    # Process query through RAG agent
    result = await rag_agent.process_query(
        query=request.query,
        project_id=str(request.project_id),
        conversation_id=str(conversation.id) if conversation else None,
        mode=search_mode,
    )
    
    # Save user message
    user_message = Message(
        id=uuid.uuid4(),
        conversation_id=conversation.id,
        user_id=current_user.id,
        role="user",
        content=request.query,
        citations=[],
        tokens_used=0,
        latency_ms=0,
    )
    db.add(user_message)
    
    # Save assistant message
    assistant_message = Message(
        id=uuid.uuid4(),
        conversation_id=conversation.id,
        user_id=current_user.id,
        role="assistant",
        content=result["answer"],
        citations=result["citations"],
        tokens_used=result["tokens_used"],
        latency_ms=result["latency_ms"],
        model_used=settings.GROQ_MODEL_PRIMARY,
    )
    db.add(assistant_message)

    # Update conversation timestamp
    conversation.updated_at = datetime.now(timezone.utc)

    await db.commit()

    await log_usage(
        db, current_user, endpoint="query",
        project_id=request.project_id,
        tokens_used=result["tokens_used"],
        latency_ms=result["latency_ms"],
    )

    return QueryResponse(
        answer=result["answer"],
        citations=result["citations"],
        tokens_used=result["tokens_used"],
        latency_ms=result["latency_ms"],
        search_results_count=result["search_results_count"],
        conversation_id=conversation.id,
        message_id=assistant_message.id,
        error=result.get("error"),
    )


@router.post("/search", response_model=List[dict])
async def search_only(
    request: QueryRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Search without LLM generation (for debugging/retrieval only)."""
    # Verify project access
    project_result = await db.execute(
        select(Project).where(Project.id == request.project_id)
    )
    project = project_result.scalar_one_or_none()
    
    if not project:
        raise NotFoundError("Project", str(request.project_id))
    
    member_result = await db.execute(
        select(ProjectMember).where(
            ProjectMember.project_id == request.project_id,
            ProjectMember.user_id == current_user.id
        )
    )
    member = member_result.scalar_one_or_none()
    
    if not member and project.owner_id != current_user.id:
        raise AuthorizationError("Not a member of this project")
    
    # QueryMode (persisted on Conversation/Message) and SearchMode (query
    # execution) share the same two values, so this is a direct pass-through.
    search_mode = SearchMode(request.mode.value)
    
    results = await hybrid_search.search(
        query=request.query,
        project_id=str(request.project_id),
        mode=search_mode,
        top_k=request.top_k,
        filters=request.filters,
    )
    
    return [
        {
            "chunk_id": r.chunk_id,
            "document_id": r.document_id,
            "content": r.content,
            "score": r.score,
            "source": r.source,
            "metadata": r.metadata,
            "chunk_index": r.chunk_index,
            "token_count": r.token_count,
        }
        for r in results
    ]


@router.post("/stream")
async def query_stream(
    request: QueryRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Process a query with streaming response (Server-Sent Events)."""
    # Verify project access
    project_result = await db.execute(
        select(Project).where(Project.id == request.project_id)
    )
    project = project_result.scalar_one_or_none()
    
    if not project:
        raise NotFoundError("Project", str(request.project_id))
    
    member_result = await db.execute(
        select(ProjectMember).where(
            ProjectMember.project_id == request.project_id,
            ProjectMember.user_id == current_user.id
        )
    )
    member = member_result.scalar_one_or_none()
    
    if not member and project.owner_id != current_user.id:
        raise AuthorizationError("Not a member of this project")

    await enforce_daily_query_quota(db, current_user)

    # Get or create conversation
    conversation = None
    if request.conversation_id:
        conv_result = await db.execute(
            select(Conversation).where(
                Conversation.id == request.conversation_id,
                Conversation.project_id == request.project_id
            )
        )
        conversation = conv_result.scalar_one_or_none()
        if not conversation:
            raise NotFoundError("Conversation", str(request.conversation_id))
    else:
        # Create new conversation
        conversation = Conversation(
            id=uuid.uuid4(),
            project_id=request.project_id,
            user_id=current_user.id,
            title=request.query[:100] + ("..." if len(request.query) > 100 else ""),
            mode=request.mode,
        )
        db.add(conversation)
        await db.flush()
    
    # Convert QueryMode to SearchMode
    # QueryMode (persisted on Conversation/Message) and SearchMode (query
    # execution) share the same two values, so this is a direct pass-through.
    search_mode = SearchMode(request.mode.value)

    async def _log_stream_usage(result: dict) -> None:
        await log_usage(
            db, current_user, endpoint="query",
            project_id=request.project_id,
            tokens_used=result.get("tokens_used", 0),
            latency_ms=result.get("latency_ms", 0),
        )

    # Return streaming response
    return await create_streaming_response(
        query=request.query,
        project_id=str(request.project_id),
        conversation_id=str(conversation.id) if conversation else None,
        mode=search_mode,
        top_k=request.top_k,
        on_complete=_log_stream_usage,
    )


@router.post("/conversations", response_model=ConversationResponse)
async def create_conversation(
    request: ConversationCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create a new conversation."""
    # Verify project access
    project_result = await db.execute(
        select(Project).where(Project.id == request.project_id)
    )
    project = project_result.scalar_one_or_none()
    
    if not project:
        raise NotFoundError("Project", str(request.project_id))
    
    member_result = await db.execute(
        select(ProjectMember).where(
            ProjectMember.project_id == request.project_id,
            ProjectMember.user_id == current_user.id
        )
    )
    member = member_result.scalar_one_or_none()
    
    if not member and project.owner_id != current_user.id:
        raise AuthorizationError("Not a member of this project")
    
    conversation = Conversation(
        id=uuid.uuid4(),
        project_id=request.project_id,
        user_id=current_user.id,
        title=request.title,
        mode=request.mode,
    )
    db.add(conversation)
    await db.commit()
    await db.refresh(conversation)
    
    return ConversationResponse(
        id=conversation.id,
        project_id=conversation.project_id,
        title=conversation.title,
        mode=conversation.mode,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        message_count=0,
    )


@router.get("/conversations", response_model=ConversationListResponse)
async def list_conversations(
    project_id: uuid.UUID,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List conversations for a project."""
    # Verify project access
    project_result = await db.execute(
        select(Project).where(Project.id == project_id)
    )
    project = project_result.scalar_one_or_none()
    
    if not project:
        raise NotFoundError("Project", str(project_id))
    
    member_result = await db.execute(
        select(ProjectMember).where(
            ProjectMember.project_id == project_id,
            ProjectMember.user_id == current_user.id
        )
    )
    member = member_result.scalar_one_or_none()
    
    if not member and project.owner_id != current_user.id:
        raise AuthorizationError("Not a member of this project")
    
    # Get conversations with message count
    from sqlalchemy import func
    subquery = select(
        Message.conversation_id,
        func.count(Message.id).label("msg_count")
    ).group_by(Message.conversation_id).subquery()
    
    query = select(
        Conversation,
        func.coalesce(subquery.c.msg_count, 0).label("message_count")
    ).outerjoin(
        subquery, Conversation.id == subquery.c.conversation_id
    ).where(
        Conversation.project_id == project_id
    ).order_by(
        desc(Conversation.updated_at)
    ).limit(limit).offset(offset)
    
    result = await db.execute(query)
    conversations = result.all()
    
    total_query = select(func.count(Conversation.id)).where(Conversation.project_id == project_id)
    total_result = await db.execute(total_query)
    total = total_result.scalar()
    
    return ConversationListResponse(
        conversations=[
            ConversationResponse(
                id=c.id,
                project_id=c.project_id,
                title=c.title,
                mode=c.mode,
                created_at=c.created_at,
                updated_at=c.updated_at,
                message_count=msg_count,
            )
            for c, msg_count in conversations
        ],
        total=total,
    )


@router.get("/conversations/{conversation_id}", response_model=ConversationResponse)
async def get_conversation(
    conversation_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get conversation details."""
    result = await db.execute(
        select(Conversation).where(Conversation.id == conversation_id)
    )
    conversation = result.scalar_one_or_none()
    
    if not conversation:
        raise NotFoundError("Conversation", str(conversation_id))
    
    # Verify access
    project_result = await db.execute(
        select(Project).where(Project.id == conversation.project_id)
    )
    project = project_result.scalar_one_or_none()
    
    member_result = await db.execute(
        select(ProjectMember).where(
            ProjectMember.project_id == project.id,
            ProjectMember.user_id == current_user.id
        )
    )
    member = member_result.scalar_one_or_none()
    
    if not member and project.owner_id != current_user.id:
        raise AuthorizationError("Not a member of this project")
    
    # Get message count
    from sqlalchemy import func
    msg_count_result = await db.execute(
        select(func.count(Message.id)).where(Message.conversation_id == conversation_id)
    )
    message_count = msg_count_result.scalar()
    
    return ConversationResponse(
        id=conversation.id,
        project_id=conversation.project_id,
        title=conversation.title,
        mode=conversation.mode,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        message_count=message_count,
    )


@router.get("/conversations/{conversation_id}/messages", response_model=List[MessageResponse])
async def get_messages(
    conversation_id: uuid.UUID,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get messages for a conversation."""
    result = await db.execute(
        select(Conversation).where(Conversation.id == conversation_id)
    )
    conversation = result.scalar_one_or_none()
    
    if not conversation:
        raise NotFoundError("Conversation", str(conversation_id))
    
    # Verify access
    project_result = await db.execute(
        select(Project).where(Project.id == conversation.project_id)
    )
    project = project_result.scalar_one_or_none()
    
    member_result = await db.execute(
        select(ProjectMember).where(
            ProjectMember.project_id == project.id,
            ProjectMember.user_id == current_user.id
        )
    )
    member = member_result.scalar_one_or_none()
    
    if not member and project.owner_id != current_user.id:
        raise AuthorizationError("Not a member of this project")
    
    msg_query = select(Message).where(
        Message.conversation_id == conversation_id
    ).order_by(Message.created_at).limit(limit).offset(offset)
    
    msg_result = await db.execute(msg_query)
    messages = msg_result.scalars().all()
    
    return [
        MessageResponse(
            id=m.id,
            conversation_id=m.conversation_id,
            role=m.role,
            content=m.content,
            citations=m.citations,
            tokens_used=m.tokens_used,
            latency_ms=m.latency_ms,
            model_used=m.model_used,
            created_at=m.created_at,
        )
        for m in messages
    ]


@router.delete("/conversations/{conversation_id}")
async def delete_conversation(
    conversation_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Delete a conversation (owner only)."""
    result = await db.execute(
        select(Conversation).where(Conversation.id == conversation_id)
    )
    conversation = result.scalar_one_or_none()
    
    if not conversation:
        raise NotFoundError("Conversation", str(conversation_id))
    
    # Only owner can delete
    if conversation.user_id != current_user.id:
        raise AuthorizationError("Only conversation owner can delete")
    
    await db.delete(conversation)
    await db.commit()
    
    return {"message": "Conversation deleted"}


@router.get("/modes")
async def get_search_modes():
    """Get available search modes."""
    return {
        "modes": [
            {"value": "quick", "label": "Quick", "description": "Fast vector-only search"},
            {"value": "hybrid", "label": "Hybrid", "description": "Vector + keyword search, fused with RRF"},
        ]
    }