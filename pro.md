# PetCare-RAG 改进方案

> 基于当前代码库（2026-06-27 状态）的深度审查，按优先级分 P0/P1/P2 三档提出改进建议。

---

## 一、检索质量（P0 — 核心体验）

### 1.1 BM25 分词升级

**现状**：`retriever.py:138-139` 使用字符级分词 `[[char for char in text] for text in texts]`，对英文完全失效，对中文也无法捕捉词级语义。

**方案**：
- 中文用 `jieba` 分词，英文用空格分词，自动检测语言或同时执行
- 在 `_bm25_search` 中检测文本语言后选择分词策略

```python
# 改进后示意
import jieba

def _tokenize(text: str) -> list[str]:
    # 简单语言检测：若 ASCII 占比 > 70% 视为英文
    ascii_chars = sum(1 for c in text if ord(c) < 128)
    if ascii_chars / max(len(text), 1) > 0.7:
        return text.lower().split()  # 英文按空格分词
    return list(jieba.cut(text))     # 中文用结巴分词
```

**文件**：`app/core/retriever.py`，依赖新增 `jieba` 到 `requirements.txt`。

---

### 1.2 重排序（Re-rank）

**现状**：RRF 融合直接返回 Top-K，无精排环节。向量检索召回 10 条，融合后取 5 条，可能丢失最相关结果。

**方案**：
- 引入 `BAAI/bge-reranker-v2-m3` CrossEncoder，检索阶段取 `top_k * 3` 条候选，经 reranker 重排序后截取 `top_k`
- 在 `retriever.py` 新增 `_rerank()` 方法，可配置开关（`RERANK_ENABLED=true/false`）

```
粗排（向量+BM25 → Top 15）→ 精排（CrossEncoder → Top 5）
```

**文件**：`app/core/retriever.py`、`app/config.py`、`requirements.txt`。

---

### 1.3 Query 改写

**现状**：用户原始问题直接检索。若问题表述模糊、与知识库术语不匹配，召回率骤降。

**方案**：
- 在检索前用 LLM 对问题进行改写/扩展（生成 2-3 个变体），合并多轮检索结果
- 轻量方案：仅做关键词提取 + 同义词扩展（无需 LLM 调用）
- 在 `RAGEngine.query()` 中插入 `_rewrite_query()` 步骤

**文件**：`app/core/rag_engine.py`。

---

## 二、文档处理（P1）

### 2.1 PDF 加载优化

**现状**：`PyPDFLoader` 不支持 OCR（扫描件 PDF 无法提取文本），不提取表格/图片。

**方案**：
- 扫描件 PDF：集成 `pytesseract` + `pdf2image` 做 OCR
- 自动检测：若 `PyPDFLoader` 提取文本为空或极短，自动降级到 OCR 管线
- 在 `ingestion.py` 增加 `_load_with_ocr_fallback()` 方法

**文件**：`app/services/ingestion.py`。

---

### 2.2 更多文件格式支持

**现状**：仅支持 PDF / MD / TXT。

**方案**：
- 新增 `.docx`（`python-docx`）、`.csv`（`csv` 标准库）、`.html`（`beautifulsoup4` 预处理）
- 统一的 `LoaderFactory` 根据扩展名分发

**文件**：`app/services/ingestion.py`。

---

### 2.3 文档内容预览

**现状**：文档列表只显示文件名、状态、大小，无法预览内容。

**方案**：
- 后端新增 `GET /api/v1/documents/{doc_id}/preview?lines=20` 端点，返回文档前 N 个 chunk 文本
- 前端列表新增"预览"按钮，弹出模态框展示内容

**文件**：`app/api/v1/document.py`、`app/templates/documents.html`。

---

### 2.4 批量操作

**现状**：只能逐个删除文档，不支持批量删除或重新处理。

**方案**：
- `POST /api/v1/knowledge-bases/{kb_id}/documents/batch-delete` 批量删除
- `POST /api/v1/documents/{doc_id}/reprocess` 重新摄入（失败后重试）

**文件**：`app/api/v1/document.py`。

---

## 三、对话体验（P1）

### 3.1 推荐问题

**现状**：空状态只显示欢迎文字，用户不知道问什么。

**方案**：
- 选择知识库后，在输入框上方展示 3-5 条推荐问题
- 基于知识库文档摘要自动生成（LLM 调用一次，缓存结果），或配置固定推荐列表

**文件**：`app/templates/index.html`。

---

### 3.2 会话重命名

**现状**：会话标题自动取首条问题前 30 字符，不可编辑。

**方案**：
- 后端：`PATCH /api/v1/conversations/{conv_id}` 支持 `title` 字段更新
- 前端：双击标题行进入编辑模式，回车保存

**文件**：`app/api/v1/conversation.py`、`app/templates/index.html`。

---

### 3.3 答案反馈（👍👎）

**现状**：无反馈机制，无法评估答案质量。

**方案**：
- `Message` ORM 新增 `feedback` 字段（`NULL` / `"positive"` / `"negative"`）
- `PUT /api/v1/messages/{msg_id}/feedback` 端点
- 前端每条 AI 回复底部加 👍👎 按钮
- 收集的反馈可用于评估检索效果、优化阈值

**文件**：`app/models/conversation.py`、`app/models/schemas.py`、`app/api/v1/conversation.py`、`app/templates/index.html`。

---

### 3.4 对话导出

**现状**：无法导出对话记录。

**方案**：
- `GET /api/v1/conversations/{conv_id}/export?format=md` 返回 Markdown 格式对话
- 前端加"导出"按钮，触发下载

**文件**：`app/api/v1/conversation.py`。

---

## 四、可观测性（P1）

### 4.1 结构化日志

**现状**：`logging.getLogger(__name__)` 直接输出，无格式、无文件持久化、无级别过滤。

**方案**：
- 引入 `loguru` 替代标准 logging，配置 JSON 格式日志 + 按天轮转
- 关键链路（检索→生成）记录结构化字段：`kb_id`、`question`、`retrieved_count`、`latency_ms`、`token_usage`

**文件**：全项目 `logging` → `loguru`，新增 `app/core/logging.py`。

---

### 4.2 Token 用量统计

**现状**：LLM 调用无用量追踪。

**方案**：
- `generate()` / `generate_stream()` 返回 token 信息（LangChain `ChatOpenAI` 已支持 `usage_metadata`）
- `Message` 表新增 `token_count` 字段
- 前端会话区底部展示本轮 token 消耗

**文件**：`app/core/llm.py`、`app/models/conversation.py`。

---

### 4.3 简单 Dashboard

**现状**：无数据看板，不知道知识库使用情况。

**方案**：
- 新增 `/dashboard` 页面，展示：
  - 总知识库数、文档数、会话数
  - 近 7 天问答量趋势
  - 检索命中率（有结果 vs 无结果的比例）
- 数据来源：`Message` + `Document` 表聚合查询

**文件**：新增 `app/templates/dashboard.html`、`app/main.py` 路由。

---

## 五、性能优化（P1）

### 5.1 语义缓存

**现状**：相同/相似问题每次都走完整检索+生成链路，浪费 LLM 调用。

**方案**：
- 将用户问题向量化，查询 `questions_cache` Chroma collection
- 若命中相似问题（cosine similarity > 0.95），直接返回缓存答案
- 缓存键 = 问题向量，值 = 答案 + 溯源 + 时间戳
- 在 `RAGEngine.query()` 检索前插入缓存检查

**文件**：`app/core/rag_engine.py`、`app/db/vector_store.py`。

---

### 5.2 Embedding GPU 加速

**现状**：`EMBEDDING_DEVICE=cpu`，大批量文档摄入慢。

**方案**：
- `.env` 中说明 GPU 配置方式：安装 `faiss-gpu` / 设置 `EMBEDDING_DEVICE=cuda`
- 自动检测 CUDA 可用性并 warn 用户当前使用 CPU

**文件**：`app/core/embedding.py`。

---

### 5.3 文档处理进度通知

**现状**：前端轮询，小文件也要等 1.5 秒才能看到更新。

**方案**：
- 文档处理完成后，通过 SSE 推送状态变更事件
- 前端 `EventSource` 监听 `/api/v1/documents/events`，收到事件后即时更新

**文件**：`app/api/v1/document.py`（新增 SSE 端点）、`app/services/ingestion.py`（处理完成后发布事件）。

---

## 六、安全与可靠性（P2）

### 6.1 API 鉴权

**现状**：无任何认证，任何人可访问所有端点。CORS `allow_origins=["*"]`。

**方案**：
- 最小方案：`X-API-Key` Header 校验，`.env` 配置 `API_KEY`
- 中等方案：JWT + 用户系统（`python-jose` + `passlib`）
- 建议先用 API Key 方案快速落地

**文件**：新增 `app/api/deps.py` 的 `verify_api_key` 依赖、`app/main.py` 全局中间件。

---

### 6.2 请求限流

**现状**：无频率限制，可无限调用 LLM API 产生费用。

**方案**：
- `slowapi`（基于 `limits` 库）+ FastAPI 集成
- `/chat` / `/chat/stream` 端点：每人每分钟 20 次
- 超出限制返回 429

**文件**：`app/main.py`、`requirements.txt`。

---

### 6.3 内容安全

**现状**：无输入过滤，恶意 prompt 直接喂给 LLM。

**方案**：
- 在 `chat.py` 端点进行问题长度限制（已有 Pydantic `min_length=1`，加 `max_length=2000`）
- 可选：接入简单关键词黑名单过滤
- 上传文件大小限制：`UploadFile` 加 `max_size` 校验（当前无限制）

**文件**：`app/api/v1/chat.py`、`app/api/v1/document.py`、`app/models/schemas.py`。

---

### 6.4 数据备份

**现状**：SQLite + Chroma 数据在本地 `data/` 目录，无备份机制。

**方案**：
- `POST /api/v1/system/backup` 端点：将 `data/*.db` + `data/chroma/` 打包为 zip 下载
- 或在 `lifespan` 中注册定时备份任务（每天凌晨压缩到 `data/backups/`）

**文件**：`app/api/v1/system.py`。

---

## 七、工程化（P2）

### 7.1 Docker 化

**现状**：无 Dockerfile，仅在 PRD 中提到 Docker Compose。

**方案**：
```
petcare-rag/
├── Dockerfile
├── docker-compose.yml
├── .dockerignore
```
- Dockerfile：`python:3.11-slim` 为基础镜像，安装依赖，暴露 8000
- docker-compose：单服务启动，挂载 `data/` + `uploads/` + `.env`

**文件**：新增 3 个文件。

---

### 7.2 数据库迁移

**现状**：`Base.metadata.create_all` 在 `lifespan` 中执行，无法处理 schema 变更。

**方案**：
- 集成 Alembic：`alembic init` → 配置 `async_sqlalchemy` → 生成迁移
- `lifespan` 中改为 `alembic upgrade head`（不自动创建表）

**文件**：新增 `alembic/` 目录，修改 `app/main.py`。

---

### 7.3 测试覆盖

**现状**：仅 12 个测试，覆盖基础 CRUD + chat 空参校验。检索链路、文档摄入、SSE 流式均无测试。

**方案**：
- 新增 `tests/test_ingestion.py`：测试 PDF 加载 → 分块 → 向量化全链路（使用小样本 PDF）
- 新增 `tests/test_retriever.py`：测试向量检索、BM25 检索、RRF 融合（使用预置 Chroma fixture）
- 新增 `tests/test_rag_engine.py`：Mock LLM 测试 prompt 组装正确性
- 目标：覆盖率从当前约 30% 提升到 70%+

**文件**：`tests/` 目录新增 3 个文件。

---

## 八、实施路线图

```
Phase 1（1-2 周）—— P0 检索质量
├── BM25 分词升级（jieba + 空格）
├── 多语言 Embedding 配置指引
└── Reranker 集成

Phase 2（1-2 周）—— P1 体验 + 性能
├── 语义缓存
├── 推荐问题
├── 会话重命名
├── 答案反馈
└── 结构化日志 + Token 统计

Phase 3（1 周）—— P1 文档处理
├── OCR fallback
├── DOCX / CSV / HTML 支持
├── 文档预览
└── 批量操作

Phase 4（1 周）—— P2 工程化
├── Docker + docker-compose
├── Alembic 迁移
├── API Key 鉴权
├── 请求限流
└── Dashboard 看板
```

---

## 九、风险提示

| 风险 | 说明 |
|------|------|
| Reranker 推理延迟 | CrossEncoder 每轮增加 ~200ms，建议异步批量推理 |
| jieba 分词粒度 | 宠物医学术语（如"猫瘟热"）可能被错误切分，需维护自定义词典 |
| OCR 准确性 | 扫描件 PDF 的 OCR 结果可能包含乱码，污染检索质量，需加人工审核入口 |
| 语义缓存命中率 | 缓存需要额外 Chroma collection 维护，冷启动阶段收益有限 |
