"""文档智能分块 —— RecursiveCharacterTextSplitter 封装。"""

from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.config import get_settings


def build_splitter(
    chunk_size: int | None = None,
    chunk_overlap: int | None = None,
) -> RecursiveCharacterTextSplitter:
    """创建文本分块器。

    根据 langchain 文档，使用可感知语义边界的递归字符分割策略：
    优先在段落、换行、句子、空格等自然边界处分割。
    """
    settings = get_settings()
    return RecursiveCharacterTextSplitter(
        chunk_size=chunk_size or settings.CHUNK_SIZE,
        chunk_overlap=chunk_overlap or settings.CHUNK_OVERLAP,
        separators=["\n\n", "\n", "。", ".", " ", ""],
        keep_separator=True,
    )
