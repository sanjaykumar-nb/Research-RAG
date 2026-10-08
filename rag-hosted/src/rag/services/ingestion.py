"""Document ingestion pipeline: download -> parse -> chunk -> embed -> index.

Runs via FastAPI BackgroundTasks in the same process (no separate worker
service - see the hosting plan for why).

Every status transition is committed as it happens, so `GET /documents/{id}`
always reflects reality and a crash mid-pipeline leaves the document at
FAILED with a message rather than stuck at PENDING forever.
"""
import os
import tempfile
from datetime import datetime, timezone
from typing import List

from sqlalchemy import select, delete

from ..database import async_session_maker
from ..models.orm_models import Chunk, Document, DocumentStatus, Project
from ..services.chunking import chunk_document
from ..services.document_processor import parser_registry
from ..services.embedding import embedding_service
from ..services.logging import get_logger
from ..services.storage import r2_storage

logger = get_logger(__name__)


async def process_document(document_id: str, project_id: str) -> None:
    """Parse, chunk, embed and index an uploaded document."""
    async with async_session_maker() as db:
        result = await db.execute(select(Document).where(Document.id == document_id))
        document = result.scalar_one_or_none()
        if not document:
            logger.error(f"Document {document_id} not found, skipping ingestion")
            return

        document.status = DocumentStatus.PROCESSING
        document.error_message = None
        await db.commit()

        try:
            domain = await _get_project_domain(db, project_id)
            chunks_data = await _extract_chunks(document, domain)

            if not chunks_data:
                raise ValueError("No extractable text found in document")

            chunk_rows = await _persist_chunks(db, document, project_id, chunks_data)

            # Index into the vector store using the *persisted* chunk ids, so
            # a search hit can be traced back to its database row.
            for chunk_data, row in zip(chunks_data, chunk_rows):
                chunk_data["id"] = str(row.id)
                chunk_data["document_id"] = str(document.id)

            indexed = await embedding_service.index_chunks(project_id, chunks_data)
            if not indexed:
                raise RuntimeError("Vector indexing failed")

            for row in chunk_rows:
                row.qdrant_point_id = str(row.id)

            document.chunks_count = len(chunk_rows)
            document.status = DocumentStatus.INDEXED
            document.processed_at = datetime.now(timezone.utc)
            await db.commit()

            logger.info(f"Document {document_id} indexed: {len(chunk_rows)} chunks")

        except Exception as e:
            logger.error(f"Document {document_id} processing failed: {e}")
            await db.rollback()
            await _mark_failed(db, document_id, project_id, str(e))


async def _mark_failed(db, document_id: str, project_id: str, error: str) -> None:
    """Record a failure and leave the document in a cleanly retryable state.

    A partial run can leave chunk rows written but vectors un-indexed (or the
    reverse). Rather than trust which half survived, drop both so FAILED
    always means "nothing indexed" and a retry starts from a clean slate.
    The document is re-fetched because the caller's rollback expired it.
    """
    try:
        await db.execute(delete(Chunk).where(Chunk.document_id == document_id))
        await embedding_service.vector_store.delete_document_chunks(project_id, str(document_id))
    except Exception as cleanup_error:
        logger.warning(f"Cleanup after failure of {document_id} was incomplete: {cleanup_error}")

    result = await db.execute(select(Document).where(Document.id == document_id))
    document = result.scalar_one_or_none()
    if not document:
        return

    document.status = DocumentStatus.FAILED
    document.error_message = error[:2000]
    document.chunks_count = 0
    await db.commit()


async def _get_project_domain(db, project_id: str) -> str:
    """Look up a project's domain to pick the right chunking strategy."""
    result = await db.execute(select(Project.domain).where(Project.id == project_id))
    return result.scalar_one_or_none() or "general"


async def _extract_chunks(document: Document, domain: str) -> List[dict]:
    """Download, decrypt, parse and chunk a document's bytes."""
    content = r2_storage.download_object(document.r2_key)
    if content is None:
        raise RuntimeError(f"Failed to download {document.r2_key} from storage")

    # Documents uploaded via /upload are encrypted at rest with a per-document
    # key; presigned uploads are not. Decrypt only when a key is recorded.
    if document.r2_encryption_key:
        content = r2_storage.decrypt_with_key(content, document.r2_encryption_key)

    ext = os.path.splitext(document.original_filename)[1]
    tmp_path = None
    try:
        # Parsers take a path, not bytes, so the payload has to land on disk
        # briefly. delete=False + explicit cleanup because Windows won't let
        # the parser reopen a still-open NamedTemporaryFile.
        with tempfile.NamedTemporaryFile(mode="wb", suffix=ext, delete=False) as tmp:
            tmp.write(content)
            tmp_path = tmp.name

        try:
            parsed = parser_registry.parse(tmp_path)
        except Exception as e:
            # Parser errors embed the server-side temp path; error_message is
            # returned to API callers, so report the filename they gave us.
            raise ValueError(
                f"Could not parse '{document.original_filename}': the file may be "
                f"corrupt or not a valid {ext or 'document'} file"
            ) from e
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError as e:
                logger.warning(f"Could not remove temp file {tmp_path}: {e}")

    return chunk_document(
        parsed.content,
        chunk_type="auto",
        metadata={
            "file_type": ext.lower(),
            "parser": parsed.metadata.get("parser", "unknown"),
            "domain": domain,
        },
    )


async def _persist_chunks(db, document: Document, project_id: str, chunks_data: List[dict]) -> List[Chunk]:
    """Replace this document's chunk rows with a freshly parsed set."""
    # Reprocessing the same document must not accumulate duplicates, in
    # Postgres or in the vector store.
    await db.execute(delete(Chunk).where(Chunk.document_id == document.id))
    await embedding_service.vector_store.delete_document_chunks(project_id, str(document.id))

    rows = [
        Chunk(
            project_id=document.project_id,
            document_id=document.id,
            content=chunk["content"],
            chunk_index=chunk["chunk_index"],
            token_count=chunk.get("token_count", 0),
            chunk_metadata=chunk.get("metadata", {}),
        )
        for chunk in chunks_data
    ]
    db.add_all(rows)
    await db.flush()  # assign ids without ending the transaction
    return rows
