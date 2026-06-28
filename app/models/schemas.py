"""Pydantic 请求/响应模型 —— API 契约层。"""

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


# ==================== 枚举 ====================

class DocumentStatusEnum(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class MessageRoleEnum(str, Enum):
    USER = "user"
    ASSISTANT = "assistant"


# ==================== 知识库 ====================

class KnowledgeBaseCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255, description="知识库名称")
    description: str | None = Field(None, max_length=1024, description="知识库描述")


class KnowledgeBaseUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=255)
    description: str | None = Field(None, max_length=1024)


class KnowledgeBaseResponse(BaseModel):
    id: str
    name: str
    description: str | None
    document_count: int = 0
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class KnowledgeBaseListResponse(BaseModel):
    items: list[KnowledgeBaseResponse]
    total: int


# ==================== 文档 ====================

class DocumentResponse(BaseModel):
    id: str
    knowledge_base_id: str
    filename: str
    file_type: str
    file_size: int
    chunk_count: int
    status: DocumentStatusEnum
    error_message: str | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class DocumentListResponse(BaseModel):
    items: list[DocumentResponse]
    total: int


class DocumentStatusResponse(BaseModel):
    id: str
    filename: str
    status: DocumentStatusEnum
    chunk_count: int
    error_message: str | None


# ==================== 会话 ====================

class ConversationCreate(BaseModel):
    knowledge_base_id: str = Field(..., description="关联的知识库 ID")
    title: str = Field("新对话", max_length=255)


class ConversationResponse(BaseModel):
    id: str
    knowledge_base_id: str
    title: str
    message_count: int = 0
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ConversationListResponse(BaseModel):
    items: list[ConversationResponse]
    total: int


# ==================== 消息 ====================

class SourceInfo(BaseModel):
    document_id: str
    filename: str
    chunk_index: int
    text: str
    score: float


class MessageResponse(BaseModel):
    id: str
    conversation_id: str
    role: MessageRoleEnum
    content: str
    sources: list[SourceInfo] | None
    created_at: datetime

    model_config = {"from_attributes": True}


# ==================== 问答 ====================

class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, description="用户问题")
    conversation_id: str | None = Field(None, description="会话 ID，为空则新建会话")
    knowledge_base_id: str = Field(..., description="知识库 ID")
    top_k: int | None = Field(None, ge=1, le=20, description="检索数量覆盖")


class ChatResponse(BaseModel):
    conversation_id: str
    answer: str
    sources: list[SourceInfo] = []
    message_id: str


class ChatStreamChunk(BaseModel):
    type: str  # "token" | "sources" | "done" | "error"
    content: str = ""
    sources: list[SourceInfo] = []
    conversation_id: str = ""
    message_id: str = ""


# ==================== 系统配置 ====================

class SystemConfigResponse(BaseModel):
    llm_provider: str
    llm_model: str
    embedding_provider: str
    embedding_model: str
    retrieval_top_k: int
    retrieval_similarity_threshold: float
    bm25_weight: float
    vector_weight: float
    chunk_size: int
    chunk_overlap: int


class SystemConfigUpdate(BaseModel):
    retrieval_top_k: int | None = Field(None, ge=1, le=50)
    retrieval_similarity_threshold: float | None = Field(None, ge=0.0, le=1.0)
    bm25_weight: float | None = Field(None, ge=0.0, le=1.0)
    vector_weight: float | None = Field(None, ge=0.0, le=1.0)


class HealthCheckResponse(BaseModel):
    status: str  # "healthy" | "degraded" | "unhealthy"
    components: dict[str, dict[str, Any]]
