"""应用配置中心 —— 通过 pydantic-settings 从 .env / 环境变量加载。"""

from pathlib import Path
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """全局配置。"""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ---- 项目根目录 ----
    PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent

    # ========== LLM ==========
    LLM_PROVIDER: str = "deepseek"
    LLM_MODEL: str = "deepseek-chat"
    LLM_API_KEY: str = ""
    LLM_BASE_URL: str = "https://api.deepseek.com"
    LLM_TEMPERATURE: float = 0.3

    # ========== Embedding ==========
    EMBEDDING_PROVIDER: str = "huggingface"
    EMBEDDING_MODEL: str = "BAAI/bge-small-zh-v1.5"
    EMBEDDING_API_KEY: str = ""
    EMBEDDING_BASE_URL: str = ""
    EMBEDDING_DEVICE: str = "cpu"
    EMBEDDING_NORMALIZE: bool = True

    # ========== 数据库 ==========
    DATABASE_URL: str = "sqlite+aiosqlite:///./data/petcare.db"
    CHROMA_PERSIST_DIR: str = "./data/chroma"
    REDIS_URL: str = "redis://localhost:6379"

    @property
    def db_path(self) -> Path:
        """解析 SQLite 数据库文件的绝对路径。"""
        # 从 DATABASE_URL 提取相对路径部分
        # e.g. sqlite+aiosqlite:///./data/petcare.db → ./data/petcare.db
        db_part = self.DATABASE_URL.split(":///")[-1]
        return (self.PROJECT_ROOT / db_part).resolve()

    @property
    def chroma_path(self) -> Path:
        """Chroma 持久化目录的绝对路径。"""
        return (self.PROJECT_ROOT / self.CHROMA_PERSIST_DIR).resolve()

    # ========== 检索 ==========
    RETRIEVAL_TOP_K: int = 5
    RETRIEVAL_SIMILARITY_THRESHOLD: float = 0.7
    BM25_WEIGHT: float = 0.3
    VECTOR_WEIGHT: float = 0.7

    # ========== 重排序 ==========
    RERANK_ENABLED: bool = True
    RERANK_MODEL: str = "BAAI/bge-reranker-v2-m3"
    RERANK_TOP_N: int = 5

    # ========== Query 改写 ==========
    QUERY_REWRITE_ENABLED: bool = True

    # ========== 分块 ==========
    CHUNK_SIZE: int = 500
    CHUNK_OVERLAP: int = 50

    # ========== 服务 ==========
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    LOG_LEVEL: str = "info"


@lru_cache
def get_settings() -> Settings:
    return Settings()
