# 🐾 PetCare-RAG

基于 RAG（检索增强生成）的智能宠物护理问答系统。上传宠物护理/医疗文档，构建知识库，通过混合检索 + LLM 生成精准的中文问答。

## 特性

- **混合检索**：向量语义搜索 + BM25 关键词搜索，通过 RRF（Reciprocal Rank Fusion）融合，兼顾语义与关键词匹配
- **多知识库管理**：支持创建多个知识库，每个知识库独立隔离（独立 Chroma collection）
- **异步文档处理**：上传 PDF 后异步完成文本分割 → 向量嵌入 → 入库，前端轮询状态
- **Query 改写**：自动将用户口语化问题改写为更精准的检索查询
- **重排序**：使用 BGE-Reranker 对召回结果二次排序，提升相关性
- **流式对话**：支持 SSE 流式输出，边生成边返回
- **运行时可调配置**：检索参数（Top-K、阈值、权重）无需重启即可调整

## 技术栈

| 分类 | 技术 |
|------|------|
| Web 框架 | FastAPI + Uvicorn |
| LLM | LangChain + DeepSeek（兼容 OpenAI API） |
| 向量数据库 | Chroma |
| Embedding | HuggingFace（BAAI/bge-small-zh-v1.5）/ OpenAI 兼容 API |
| 关系数据库 | SQLAlchemy (async) + SQLite（WAL 模式） |
| 中文分词 | Jieba + BM25 |
| 重排序 | BGE-Reranker-v2-m3 |
| 前端模板 | Jinja2 + Alpine.js |

## 项目结构

```
PetCare-RAG/
├── app/
│   ├── main.py              # FastAPI 入口，挂载路由与静态文件
│   ├── config.py            # 配置中心（pydantic-settings，从 .env 加载）
│   ├── api/
│   │   ├── deps.py          # 依赖注入（get_db）
│   │   └── v1/
│   │       ├── router.py    # /api/v1 路由聚合
│   │       ├── chat.py      # POST /chat、POST /chat/stream (SSE)
│   │       ├── knowledge_base.py  # 知识库 CRUD
│   │       ├── document.py  # 文档上传/列表/删除 + 后台异步处理
│   │       ├── conversation.py    # 对话管理 CRUD
│   │       └── system.py    # GET /health、GET/PUT /config
│   ├── core/
│   │   ├── rag_engine.py    # RAG 编排：检索 → 改写 → 重排 → 生成
│   │   ├── retriever.py     # 混合检索器（向量 + BM25 + RRF）
│   │   ├── llm.py           # LLM 封装（同步 + 流式）
│   │   ├── embedding.py     # Embedding 调度（HuggingFace / API）
│   │   ├── splitter.py      # 中文友好的文本分割器
│   │   └── prompt.py        # RAG 系统提示词模板
│   ├── models/
│   │   ├── base.py          # SQLAlchemy 声明基类
│   │   ├── knowledge_base.py
│   │   ├── document.py
│   │   ├── conversation.py
│   │   └── schemas.py       # Pydantic 请求/响应模型
│   ├── db/
│   │   ├── session.py       # 异步 SQLAlchemy 引擎
│   │   ├── vector_store.py  # Chroma 向量存储
│   │   └── redis_client.py  # Redis 客户端（预留）
│   ├── services/
│   │   ├── chat.py          # 对话创建 + 消息持久化
│   │   └── ingestion.py     # 文档处理流水线
│   ├── templates/           # Jinja2 页面模板
│   └── static/              # CSS 等静态资源
└── tests/                   # 测试用例
```

## 快速开始

### 1. 环境准备

- Python 3.10+
- Git

### 2. 克隆项目

```bash
git clone https://github.com/A-animatenagi/PetCare-RAG.git
cd PetCare-RAG
```

### 3. 创建虚拟环境并安装依赖

```bash
python -m venv .venv

# Windows
.venv\Scripts\activate

# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
```

### 4. 配置环境变量

```bash
copy .env.example .env   # Windows
# cp .env.example .env   # macOS / Linux
```

编辑 `.env`，填入必要配置：

```env
# LLM（必填）
LLM_PROVIDER=deepseek
LLM_MODEL=deepseek-chat
LLM_API_KEY=你的DeepSeek_API_Key
LLM_BASE_URL=https://api.deepseek.com

# Embedding（可选修改）
EMBEDDING_PROVIDER=huggingface
EMBEDDING_MODEL=BAAI/bge-small-zh-v1.5

# 数据库（默认即可）
DATABASE_URL=sqlite+aiosqlite:///./data/petcare.db
CHROMA_PERSIST_DIR=./data/chroma
```

### 5. 启动服务

```bash
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

浏览器打开 http://localhost:8000 即可使用。

### 6. 运行测试

```bash
# 运行全部测试
python -m pytest tests/ -v

# 运行单个测试
python -m pytest tests/test_chat.py -v
```

## 主要 API

| 端点 | 说明 |
|------|------|
| `GET /` | 前端页面 |
| `GET /api/v1/health` | 健康检查 |
| `GET/PUT /api/v1/config` | 查看/修改配置 |
| `POST /api/v1/knowledge-bases` | 创建知识库 |
| `GET /api/v1/knowledge-bases` | 列出知识库 |
| `DELETE /api/v1/knowledge-bases/{id}` | 删除知识库 |
| `POST /api/v1/knowledge-bases/{id}/documents` | 上传文档 |
| `GET /api/v1/knowledge-bases/{id}/documents` | 列出文档 |
| `POST /api/v1/chat` | 同步聊天 |
| `POST /api/v1/chat/stream` | 流式聊天 (SSE) |
| `POST /api/v1/conversations` | 创建对话 |
| `GET /api/v1/conversations/{id}` | 获取对话 |

## 配置项说明

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `LLM_PROVIDER` | deepseek | LLM 提供商 |
| `LLM_MODEL` | deepseek-chat | 模型名 |
| `EMBEDDING_PROVIDER` | huggingface | embedding 方式 |
| `RETRIEVAL_TOP_K` | 5 | 检索返回数 |
| `RETRIEVAL_SIMILARITY_THRESHOLD` | 0.7 | 相似度阈值 |
| `VECTOR_WEIGHT` | 0.7 | 向量检索权重 |
| `BM25_WEIGHT` | 0.3 | BM25 检索权重 |
| `CHUNK_SIZE` | 500 | 文本分块大小 |
| `CHUNK_OVERLAP` | 50 | 分块重叠大小 |
| `RERANK_ENABLED` | true | 启用重排序 |
| `QUERY_REWRITE_ENABLED` | true | 启用 Query 改写 |

## 许可证

MIT License
