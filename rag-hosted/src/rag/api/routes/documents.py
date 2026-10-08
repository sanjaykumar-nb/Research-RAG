"""Document Upload and Management API Routes."""
import uuid
from datetime import datetime
from typing import List, Optional
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response, status, UploadFile, File, Query
from pydantic import BaseModel, ConfigDict, field_serializer
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, desc

from ...config import settings
from ...database import get_db
from ...models.orm_models import Document, DocumentStatus, Chunk, User
from ...security import get_current_user, get_current_project
from ...services.embedding import vector_store
from ...services.storage import r2_storage
from ...services.ingestion import process_document

router = APIRouter(prefix="/documents", tags=["Documents"])


# Pydantic Models
class PresignedUrlResponse(BaseModel):
    upload_url: str
    object_key: str
    expires_in: int
    expires_at: str


class DocumentResponse(BaseModel):
    # Typed as their real ORM types (UUID/datetime/enum) with serializers to
    # emit strings. Declaring them as `str` looks equivalent but fails: in
    # Pydantic v2 from_attributes does not coerce UUID/datetime to str.
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    filename: str
    original_filename: str
    content_type: str
    size_bytes: int
    status: DocumentStatus
    chunks_count: int
    created_at: datetime
    processed_at: Optional[datetime] = None
    error_message: Optional[str] = None

    @field_serializer("id")
    def _ser_id(self, value: uuid.UUID) -> str:
        return str(value)

    @field_serializer("status")
    def _ser_status(self, value: DocumentStatus) -> str:
        return value.value

    @field_serializer("created_at", "processed_at")
    def _ser_dt(self, value: Optional[datetime]) -> Optional[str]:
        return value.isoformat() if value else None


class DocumentListResponse(BaseModel):
    documents: List[DocumentResponse]
    total: int
    page: int
    page_size: int


class PresignRequest(BaseModel):
    filename: str
    content_type: str
    size_bytes: int


class ConfirmUploadRequest(BaseModel):
    object_key: str
    filename: str
    content_type: str
    size_bytes: int


@router.post("/presign", response_model=PresignedUrlResponse)
async def get_presigned_upload_url(
    request: PresignRequest,
    project_id: uuid.UUID = Depends(get_current_project),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Get presigned URL for direct upload to R2."""
    # Validate file size
    if request.size_bytes > settings.MAX_FILE_SIZE_MB * 1024 * 1024:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File size exceeds {settings.MAX_FILE_SIZE_MB}MB limit"
        )
    
    # Validate content type
    if request.content_type not in settings.ALLOWED_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Unsupported file type: {request.content_type}"
        )
    
    # Check project document limit
    result = await db.execute(
        select(func.count(Document.id)).where(Document.project_id == project_id)
    )
    doc_count = result.scalar() or 0
    
    if doc_count >= settings.FREE_TIER_DOCS_PER_PROJECT:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Document limit reached ({settings.FREE_TIER_DOCS_PER_PROJECT} per project)"
        )
    
    # Generate presigned URL
    presigned = r2_storage.generate_presigned_upload_url(
        project_id=str(project_id),
        filename=request.filename,
        content_type=request.content_type,
        expires_in=3600  # 1 hour
    )
    
    return PresignedUrlResponse(**presigned)


@router.post("/confirm", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED)
async def confirm_upload(
    request: ConfirmUploadRequest,
    background_tasks: BackgroundTasks,
    project_id: uuid.UUID = Depends(get_current_project),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Confirm upload and create document record."""
    # Verify the object actually belongs to this project. Without this check
    # a caller could hand us any other project's object_key (object keys
    # aren't secret - they're echoed back in presign responses) and register
    # someone else's file as their own document.
    expected_prefix = f"projects/{project_id}/"
    if not request.object_key.startswith(expected_prefix):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Object does not belong to this project"
        )

    # Verify object exists in storage
    if not r2_storage.object_exists(request.object_key):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Uploaded object not found in storage"
        )
    
    # Get object metadata
    metadata = r2_storage.get_object_metadata(request.object_key)
    if not metadata:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Could not retrieve object metadata"
        )
    
    # Verify size matches
    if metadata.get('content_length') != request.size_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File size mismatch"
        )
    
    # Create document record
    document = Document(
        id=uuid.uuid4(),
        project_id=project_id,
        uploader_id=current_user.id,
        filename=request.filename,
        original_filename=request.filename,
        content_type=request.content_type,
        size_bytes=request.size_bytes,
        r2_key=request.object_key,
        r2_encryption_key=None,  # Will be set if encryption is used
        status=DocumentStatus.PENDING,
        chunks_count=0,
        doc_metadata={}
    )
    
    db.add(document)
    await db.commit()
    await db.refresh(document)

    # Queue background processing (in-process; see ingestion.py)
    background_tasks.add_task(process_document, str(document.id), str(project_id))

    return DocumentResponse.model_validate(document)


@router.post("/upload", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED)
async def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    project_id: uuid.UUID = Depends(get_current_project),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Direct file upload (for smaller files)."""
    # Read file content
    content = await file.read()
    
    # Validate
    if len(content) > settings.MAX_FILE_SIZE_MB * 1024 * 1024:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File size exceeds {settings.MAX_FILE_SIZE_MB}MB limit"
        )
    
    if file.content_type not in settings.ALLOWED_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Unsupported file type: {file.content_type}"
        )

    doc_count_result = await db.execute(
        select(func.count(Document.id)).where(Document.project_id == project_id)
    )
    if (doc_count_result.scalar() or 0) >= settings.FREE_TIER_DOCS_PER_PROJECT:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Document limit reached ({settings.FREE_TIER_DOCS_PER_PROJECT} per project)"
        )

    # Upload directly to storage
    object_key = r2_storage._get_object_key(str(project_id), file.filename)
    
    # Generate per-document encryption key
    encryption_key = r2_storage.generate_encryption_key()
    encrypted_content = r2_storage.encrypt_with_key(content, encryption_key)
    
    success = r2_storage.upload_object(
        object_key=object_key,
        content=encrypted_content,
        content_type=file.content_type,
        metadata={
            'original_filename': file.filename,
            'project_id': str(project_id),
            'uploaded_by': str(current_user.id)
        }
    )
    
    if not success:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to upload to storage"
        )
    
    # Create document record
    document = Document(
        id=uuid.uuid4(),
        project_id=project_id,
        uploader_id=current_user.id,
        filename=file.filename,
        original_filename=file.filename,
        content_type=file.content_type,
        size_bytes=len(content),
        r2_key=object_key,
        r2_encryption_key=encryption_key,
        status=DocumentStatus.PENDING,
        chunks_count=0,
        doc_metadata={}
    )
    
    db.add(document)
    await db.commit()
    await db.refresh(document)

    # Queue background processing (in-process; see ingestion.py)
    background_tasks.add_task(process_document, str(document.id), str(project_id))

    return DocumentResponse.model_validate(document)


@router.get("", response_model=DocumentListResponse)
async def list_documents(
    project_id: uuid.UUID = Depends(get_current_project),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status_filter: Optional[DocumentStatus] = None
):
    """List documents in project."""

    query = select(Document).where(Document.project_id == project_id)
    
    if status_filter:
        query = query.where(Document.status == status_filter)
    
    # Get total count
    count_query = select(func.count(Document.id)).where(Document.project_id == project_id)
    if status_filter:
        count_query = count_query.where(Document.status == status_filter)
    
    total = await db.scalar(count_query) or 0
    
    # Paginate
    query = query.order_by(desc(Document.created_at))
    query = query.offset((page - 1) * page_size).limit(page_size)
    
    result = await db.execute(query)
    documents = result.scalars().all()
    
    return DocumentListResponse(
        documents=[DocumentResponse.model_validate(d) for d in documents],
        total=total,
        page=page,
        page_size=page_size
    )


@router.get("/{document_id}", response_model=DocumentResponse)
async def get_document(
    document_id: uuid.UUID,
    project_id: uuid.UUID = Depends(get_current_project),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Get document details."""
    result = await db.execute(
        select(Document).where(
            Document.id == document_id,
            Document.project_id == project_id
        )
    )
    document = result.scalar_one_or_none()
    
    if not document:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found"
        )
    
    return DocumentResponse.model_validate(document)


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: uuid.UUID,
    project_id: uuid.UUID = Depends(get_current_project),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Delete document and associated data."""
    result = await db.execute(
        select(Document).where(
            Document.id == document_id,
            Document.project_id == project_id
        )
    )
    document = result.scalar_one_or_none()
    
    if not document:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found"
        )
    
    # Delete the vectors first. The DB delete cascades to Chunk rows, but
    # Qdrant points aren't foreign-keyed to anything - miss this and the
    # deleted document's content stays searchable forever.
    await vector_store.delete_document_chunks(str(project_id), str(document_id))

    # Delete from object storage
    if document.r2_key:
        r2_storage.delete_object(document.r2_key)

    # Delete from database (cascades to chunks)
    await db.delete(document)
    await db.commit()

    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{document_id}/download")
async def download_document(
    document_id: uuid.UUID,
    project_id: uuid.UUID = Depends(get_current_project),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Get presigned download URL for document."""
    result = await db.execute(
        select(Document).where(
            Document.id == document_id,
            Document.project_id == project_id
        )
    )
    document = result.scalar_one_or_none()
    
    if not document:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found"
        )
    
    if not document.r2_key:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document content not available"
        )
    
    # Generate presigned download URL
    download_url = r2_storage.generate_presigned_download_url(
        document.r2_key,
        expires_in=3600
    )
    
    if not download_url:
        raise HTTPException(
            status_code=500,
            detail="Failed to generate download URL"
        )
    
    return {"download_url": download_url, "expires_in": 3600}


@router.get("/{document_id}/chunks")
async def get_document_chunks(
    document_id: uuid.UUID,
    project_id: uuid.UUID = Depends(get_current_project),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0)
):
    """Get chunks for a document."""
    # Verify document exists
    doc_result = await db.execute(
        select(Document).where(
            Document.id == document_id,
            Document.project_id == project_id
        )
    )
    document = doc_result.scalar_one_or_none()
    
    if not document:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found"
        )
    
    # Get chunks
    result = await db.execute(
        select(Chunk)
        .where(Chunk.document_id == document_id)
        .order_by(Chunk.chunk_index)
        .limit(limit)
        .offset(offset)
    )
    chunks = result.scalars().all()

    total = await db.scalar(
        select(func.count(Chunk.id)).where(Chunk.document_id == document_id)
    ) or 0

    return {
        "chunks": [
            {
                "id": str(c.id),
                "content": c.content,
                "chunk_index": c.chunk_index,
                "token_count": c.token_count,
                "qdrant_point_id": c.qdrant_point_id,
                "metadata": c.chunk_metadata
            }
            for c in chunks
        ],
        "total": total,
    }