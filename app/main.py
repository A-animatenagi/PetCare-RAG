"""PetCare-RAG 应用入口。"""

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.api.v1.router import router as v1_router
from app.config import get_settings
from app.db.session import enable_wal_mode, engine
from app.models.base import Base

settings = get_settings()

templates = Jinja2Templates(
    directory=str(settings.PROJECT_ROOT / "app" / "templates"),
)
# 使用非冲突分隔符：Alpine.js 使用 {{ }}，Jinja2 变量使用 {[ ]}
templates.env.variable_start_string = "{[{"
templates.env.variable_end_string = "}]}"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """启动/关闭生命周期：自动建表、清理资源。"""
    # 确保数据目录存在
    os.makedirs(settings.db_path.parent, exist_ok=True)
    os.makedirs(settings.chroma_path, exist_ok=True)
    # 确保上传目录存在
    upload_dir = settings.PROJECT_ROOT / "uploads"
    os.makedirs(upload_dir, exist_ok=True)
    # SQLite WAL 模式
    await enable_wal_mode()
    # 启动时：创建表
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    # 关闭时：清理引擎
    await engine.dispose()


app = FastAPI(
    title="PetCare-RAG",
    description="基于 RAG 的智能宠物知识库问答系统",
    version="0.1.0",
    lifespan=lifespan,
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 静态文件
static_dir = settings.PROJECT_ROOT / "app" / "static"
if static_dir.exists():
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

# API 路由
app.include_router(v1_router)


# ==================== 前端页面路由 ====================

@app.get("/")
async def page_chat(request: Request):
    """问答主界面。"""
    return templates.TemplateResponse(request=request, name="index.html")


@app.get("/knowledge-bases")
async def page_knowledge_bases(request: Request):
    """知识库管理页。"""
    return templates.TemplateResponse(request=request, name="knowledge_bases.html")


@app.get("/knowledge-bases/{kb_id}/documents")
async def page_documents(request: Request):
    """文档管理页。"""
    return templates.TemplateResponse(request=request, name="documents.html")
