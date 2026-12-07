"""Pydantic request/response schemas. Mirrored in `packages/shared/src/index.ts`."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from evidencehub.models import DocumentStatus, Role
from evidencehub.security import MIN_PASSWORD_LENGTH


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- Auth ------------------------------------------------------------------------------


class SignUpIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=200)
    full_name: str = Field(min_length=1, max_length=200)
    organization_name: str = Field(min_length=2, max_length=200)

    @field_validator("email")
    @classmethod
    def _lower(cls, v: str) -> str:
        return v.lower()


class SignInIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)

    @field_validator("email")
    @classmethod
    def _lower(cls, v: str) -> str:
        return v.lower()


class UserOut(ORMModel):
    id: uuid.UUID
    email: str
    full_name: str


class OrganizationOut(ORMModel):
    id: uuid.UUID
    name: str
    slug: str


class MembershipOut(BaseModel):
    organization: OrganizationOut
    role: Role


class MeOut(BaseModel):
    user: UserOut
    organization: OrganizationOut
    role: Role
    memberships: list[MembershipOut]


class SwitchOrgIn(BaseModel):
    organization_id: uuid.UUID


# --- Organization members -------------------------------------------------------------


class MemberOut(BaseModel):
    user_id: uuid.UUID
    email: str
    full_name: str
    role: Role
    joined_at: datetime


class MemberCreateIn(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=200)
    role: Role = Role.viewer
    password: str | None = Field(
        default=None,
        min_length=MIN_PASSWORD_LENGTH,
        max_length=200,
        description="Initial password; required only when the user does not exist yet.",
    )

    @field_validator("email")
    @classmethod
    def _lower(cls, v: str) -> str:
        return v.lower()


class MemberUpdateIn(BaseModel):
    role: Role


# --- Documents ------------------------------------------------------------------------


class DocumentOut(ORMModel):
    id: uuid.UUID
    title: str
    filename: str
    file_type: str
    mime_type: str
    size_bytes: int
    content_hash: str
    status: DocumentStatus
    error_message: str | None
    chunk_count: int
    page_count: int | None
    access_role: Role
    uploaded_by: UserOut | None
    created_at: datetime
    ingested_at: datetime | None


class DocumentListOut(BaseModel):
    items: list[DocumentOut]
    total: int


class DocumentUpdateIn(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    access_role: Role | None = None


class ChunkOut(ORMModel):
    id: uuid.UUID
    chunk_index: int
    page_number: int | None
    section_heading: str | None
    content: str
    token_count: int


# --- Retrieval / chat ------------------------------------------------------------------


class CitationOut(BaseModel):
    index: int
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    page_number: int | None
    section_heading: str | None
    snippet: str
    relevance: float | None
    source_uri: str


GroundingStatus = Literal["grounded", "refused", "unverified"]


class MessageOut(ORMModel):
    id: uuid.UUID
    role: str
    content: str
    citations: list[dict[str, Any]]
    grounding: str | None
    provider: str | None
    model: str | None
    latency_ms: int | None
    created_at: datetime
    debug: dict[str, Any] | None = None


class ConversationOut(ORMModel):
    id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime


class ConversationDetailOut(ConversationOut):
    messages: list[MessageOut]


class ConversationUpdateIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class ChatIn(BaseModel):
    conversation_id: uuid.UUID | None = None
    question: str = Field(min_length=1, max_length=2000)

    @field_validator("question")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Question must not be empty")
        return v


class SearchIn(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    k: int = Field(default=6, ge=1, le=20)


# --- Workspace overview ----------------------------------------------------------------


class WorkspaceStatsOut(BaseModel):
    documents_total: int
    documents_ready: int
    documents_processing: int
    documents_failed: int
    chunks_total: int
    conversations_total: int
    members_total: int
    recent_documents: list[DocumentOut]
