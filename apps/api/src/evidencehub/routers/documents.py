"""Document upload, listing, detail, deletion and re-ingestion."""

from __future__ import annotations

import hashlib
import logging
import uuid

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile
from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session, selectinload

from evidencehub.config import get_settings
from evidencehub.db import get_db
from evidencehub.deps import AuthContext, get_auth, require_role
from evidencehub.errors import AppError, Conflict, NotFound
from evidencehub.ingestion.validation import UploadRejected, validate_upload
from evidencehub.jobqueue import get_job_queue
from evidencehub.models import Chunk, Document, DocumentStatus, Role
from evidencehub.ratelimit import enforce
from evidencehub.schemas import ChunkOut, DocumentListOut, DocumentOut, DocumentUpdateIn
from evidencehub.storage import get_storage

router = APIRouter(prefix="/documents", tags=["documents"])
log = logging.getLogger(__name__)


def visible_documents(auth: AuthContext) -> Select[Document]:
    """Documents in the active org that this role may see."""
    return select(Document).where(
        Document.organization_id == auth.org_id,
        Document.access_role.in_(auth.role.roles_at_or_below()),
    )


def get_document_or_404(db: Session, auth: AuthContext, document_id: uuid.UUID) -> Document:
    doc = db.scalar(
        visible_documents(auth)
        .options(selectinload(Document.uploaded_by))
        .where(Document.id == document_id)
    )
    if doc is None:
        raise NotFound("Document not found.")
    return doc


@router.get("", response_model=DocumentListOut)
def list_documents(
    q: str | None = Query(default=None, max_length=200),
    status: DocumentStatus | None = None,
    file_type: str | None = Query(default=None, max_length=10),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> DocumentListOut:
    stmt = visible_documents(auth)
    if q:
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(or_(Document.title.ilike(pattern), Document.filename.ilike(pattern)))
    if status:
        stmt = stmt.where(Document.status == status)
    if file_type:
        stmt = stmt.where(Document.file_type == file_type.lower())
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(
        stmt.options(selectinload(Document.uploaded_by))
        .order_by(Document.created_at.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return DocumentListOut(items=[DocumentOut.model_validate(d) for d in items], total=total)


@router.post("", response_model=DocumentOut, status_code=201)
def upload_document(
    file: UploadFile = File(...),
    title: str | None = Form(default=None, max_length=300),
    access_role: Role = Form(default=Role.viewer),
    auth: AuthContext = Depends(require_role(Role.editor)),
    db: Session = Depends(get_db),
) -> DocumentOut:
    settings = get_settings()
    enforce("upload", str(auth.user_id), settings.rate_limit_upload_per_minute)

    # Read at most max+1 bytes so oversized uploads are rejected without buffering them all.
    # (Sync endpoint: FastAPI runs it in a worker thread, so blocking DB/file IO is fine.)
    data = file.file.read(settings.max_upload_bytes + 1)
    try:
        validated = validate_upload(
            file.filename or "upload",
            data,
            allowed_types=settings.allowed_file_types,
            max_bytes=settings.max_upload_bytes,
        )
    except UploadRejected as exc:
        raise AppError(str(exc), code=exc.code, status_code=422) from exc

    content_hash = hashlib.sha256(data).hexdigest()
    existing = db.scalar(
        select(Document).where(
            Document.organization_id == auth.org_id, Document.content_hash == content_hash
        )
    )
    if existing:
        raise Conflict(
            f"This file was already uploaded as “{existing.title}”.",
            code="duplicate_document",
            details={"document_id": str(existing.id)},
        )

    document_id = uuid.uuid4()
    key = f"{auth.org_id}/{document_id}/{validated.filename}"
    uri = get_storage().save(key, data)
    doc = Document(
        id=document_id,
        organization_id=auth.org_id,
        title=(title or "").strip() or validated.title,
        filename=validated.filename,
        file_type=validated.file_type,
        mime_type=validated.mime_type,
        size_bytes=len(data),
        content_hash=content_hash,
        storage_uri=uri,
        access_role=access_role,
        status=DocumentStatus.queued,
        uploaded_by_id=auth.user_id,
    )
    db.add(doc)
    db.commit()
    get_job_queue().enqueue_ingestion(document_id)
    log.info(
        "document_uploaded",
        extra={
            "document_id": str(document_id),
            "file_type": validated.file_type,
            "bytes": len(data),
        },
    )
    db.refresh(doc)
    return DocumentOut.model_validate(get_document_or_404(db, auth, document_id))


@router.get("/{document_id}", response_model=DocumentOut)
def get_document(
    document_id: uuid.UUID, auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> DocumentOut:
    return DocumentOut.model_validate(get_document_or_404(db, auth, document_id))


@router.patch("/{document_id}", response_model=DocumentOut)
def update_document(
    document_id: uuid.UUID,
    payload: DocumentUpdateIn,
    auth: AuthContext = Depends(require_role(Role.editor)),
    db: Session = Depends(get_db),
) -> DocumentOut:
    doc = get_document_or_404(db, auth, document_id)
    if payload.title:
        doc.title = payload.title.strip()
        db.query(Chunk).filter(
            Chunk.document_id == doc.id, Chunk.organization_id == auth.org_id
        ).update({Chunk.document_title: doc.title})
    if payload.access_role:
        doc.access_role = payload.access_role
    db.commit()
    return DocumentOut.model_validate(get_document_or_404(db, auth, document_id))


@router.get("/{document_id}/chunks", response_model=list[ChunkOut])
def list_chunks(
    document_id: uuid.UUID,
    limit: int = Query(default=200, ge=1, le=1000),
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> list[ChunkOut]:
    doc = get_document_or_404(db, auth, document_id)
    chunks = db.scalars(
        select(Chunk)
        .where(Chunk.document_id == doc.id, Chunk.organization_id == auth.org_id)
        .order_by(Chunk.chunk_index)
        .limit(limit)
    ).all()
    return [ChunkOut.model_validate(c) for c in chunks]


@router.delete("/{document_id}", status_code=204)
def delete_document(
    document_id: uuid.UUID,
    auth: AuthContext = Depends(require_role(Role.editor)),
    db: Session = Depends(get_db),
) -> Response:
    doc = get_document_or_404(db, auth, document_id)
    uri = doc.storage_uri
    # Chunks (and their vectors) are removed by ON DELETE CASCADE in the same transaction.
    db.delete(doc)
    db.commit()
    try:
        get_storage().delete(uri)
    except (OSError, ValueError):
        log.warning("document_file_delete_failed", extra={"document_id": str(document_id)})
    log.info("document_deleted", extra={"document_id": str(document_id)})
    return Response(status_code=204)


@router.post("/{document_id}/reingest", response_model=DocumentOut)
def reingest_document(
    document_id: uuid.UUID,
    auth: AuthContext = Depends(require_role(Role.editor)),
    db: Session = Depends(get_db),
) -> DocumentOut:
    doc = get_document_or_404(db, auth, document_id)
    if doc.status == DocumentStatus.processing:
        raise Conflict("This document is already being processed.")
    doc.status = DocumentStatus.queued
    doc.error_message = None
    doc.attempts = 0
    db.commit()
    get_job_queue().enqueue_ingestion(doc.id)
    return DocumentOut.model_validate(doc)
