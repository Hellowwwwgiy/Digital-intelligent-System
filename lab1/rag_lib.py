"""实验 1 公共库：语料、文本切块、seekdb 连接、检索与答案生成。"""

import os
import re
import tempfile
from pathlib import Path

import httpx
import pymysql
import pyseekdb
import pylibseekdb
from pymysql.cursors import DictCursor

BASE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BASE_DIR.parent


def _load_dotenv() -> None:
    """加载 lab1/.env 或工程根目录 .env，不覆盖已存在的环境变量。"""
    for candidate in (BASE_DIR / ".env", PROJECT_DIR / ".env"):
        if not candidate.is_file():
            continue
        for line in candidate.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()

DB_NAME = "test"
COLLECTION = "lab1_rag_chunks"
DIMENSION = 384  # all-MiniLM-L6-v2 输出维度
TOP_K = 3
MAX_DISTANCE = 0.75  # 余弦距离阈值，超过则认为与问题无关

# LLM 配置：OpenAI 兼容接口；默认指向 DeepSeek，未配置 key 时回退到离线模板生成
LLM_BASE_URL = os.environ.get("RAG_LLM_BASE_URL") or "https://api.deepseek.com/v1"
LLM_API_KEY = os.environ.get("RAG_LLM_API_KEY") or os.environ.get("DEEPSEEK_API_KEY", "")
LLM_MODEL = os.environ.get("RAG_LLM_MODEL") or "deepseek-chat"

CORPUS = {
    "doc1": (
        "seekdb overview",
        "seekdb is an AI-native database engine from OceanBase. It stores relational data, JSON "
        "documents, dense vectors and sparse vectors in one engine, so an application can run SQL "
        "filters and semantic search in a single query.\n\n"
        "It can be deployed in two modes. The embedded mode runs the engine inside the application "
        "process through the pylibseekdb Python binding, and there is no separate server to manage. "
        "The server mode exposes a MySQL compatible endpoint on port 2881 and can be shared by many "
        "clients.\n\n"
        "Every deployment keeps the catalog in the test database by default: collection metadata "
        "lives in the sdk_collections table and each collection is stored in its own physical table."
    ),
    "doc2": (
        "vector index and HNSW parameters",
        "Vector indexes in seekdb are built on the HNSW algorithm from the VSAG library. A vector "
        "index is declared per column with a fixed dimension, for example vector(384), and the "
        "distance metric is chosen when the index is created: cosine, l2 or inner_product.\n\n"
        "Three parameters control index quality and cost. M is the maximum number of neighbors per "
        "layer, default 16. ef_construction is the size of the candidate list while inserting, "
        "default 200. ef_search is the size of the candidate list at query time, default 64; raising "
        "it improves recall but increases latency.\n\n"
        "Queries that use order by cosine_distance(...) approximate are planned as VECTOR INDEX "
        "SCAN. Without the approximate keyword the engine performs an exact brute force scan and "
        "computes the distance for every row."
    ),
    "doc3": (
        "full text and hybrid search",
        "seekdb supports full-text indexes next to vector indexes. A fulltext index on a string "
        "column can use the ik parser for Chinese or the ngram parser for mixed languages, and it "
        "keeps an inverted index that is updated transactionally with the base table.\n\n"
        "Hybrid search combines keyword matching and semantic similarity: the sparse retrieval "
        "branch returns exact term matches, the dense branch returns semantically related chunks, "
        "and the two ranked lists are fused before the final top-k is returned.\n\n"
        "In practice hybrid search helps when the question contains rare identifiers such as error "
        "codes or product names, because the keyword branch still finds them even if the embedding "
        "model has never seen them."
    ),
    "doc4": (
        "deployment and operations",
        "Embedded deployment needs no extra service, but the data directory must be writable and "
        "its path must contain only ASCII characters; opening a data directory with non ASCII "
        "characters fails with seekdb_open failed code -1.\n\n"
        "Server deployment uses the same storage format and requires at least 4 CPU cores and 8 GB "
        "of memory for a small workload. The server listens on port 2881 for MySQL clients and on "
        "port 2882 for RPC traffic between observer nodes.\n\n"
        "Backups can be taken by copying the data directory while no write transaction is running, "
        "or by using obagi style tools for larger clusters. Indexes are rebuilt automatically when "
        "a table is restored, so no manual vector index maintenance is needed."
    ),
    "doc5": (
        "retrieval augmented generation",
        "Retrieval augmented generation has four stages: chunking the source documents, embedding "
        "each chunk into a vector, retrieving the top-k chunks for a question, and generating an "
        "answer that is grounded in those chunks.\n\n"
        "Chunk size trades context against precision. Small chunks such as 200 to 300 characters "
        "keep each embedding focused on one idea but may split a sentence across two chunks, so an "
        "overlap of 10 to 20 percent is commonly used to keep boundary information. Large chunks "
        "give more context per hit but blur the embedding and waste prompt tokens.\n\n"
        "Grounding matters more than fluency. A production RAG system should print the retrieved "
        "chunks next to the answer, so a reviewer can verify that every claim comes from the context."
    ),
}


def _resolve_data_dir() -> Path:
    """嵌入式引擎只接受 ASCII 数据目录，工程路径含中文时退回临时目录。"""
    override = os.environ.get("SEEKDB_LAB_DATA")
    if override:
        return Path(override)
    local = PROJECT_DIR / "seekdb_data"
    if str(local).isascii():
        return local
    return Path(tempfile.gettempdir()) / "seekdb_lab0_data"


DATA_DIR = _resolve_data_dir()


def open_client(database: str = DB_NAME) -> pyseekdb.Client:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    return pyseekdb.Client(path=str(DATA_DIR), database=database)


def open_sql_connection(client: pyseekdb.Client, database: str = DB_NAME) -> pymysql.Connection:
    client._server.get_raw_connection()  # 触发嵌入式实例初始化
    opts = dict(pylibseekdb.connection_options())
    return pymysql.connect(
        database=database, autocommit=True, charset="utf8mb4", cursorclass=DictCursor, **opts
    )


def chunk_text(text: str, size: int = 300, overlap: int = 60) -> list[str]:
    """按段落优先、句子兜底的方式切块，再给相邻块加上 overlap 字符的重叠。"""
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    pieces: list[str] = []
    buf = ""
    for paragraph in paragraphs:
        if len(paragraph) <= size:
            if len(buf) + len(paragraph) + 2 <= size:
                buf = f"{buf}\n\n{paragraph}" if buf else paragraph
            else:
                pieces.append(buf)
                buf = paragraph
            continue
        if buf:
            pieces.append(buf)
            buf = ""
        sentences = re.split(r"(?<=[.!?])\s+", paragraph)
        for sentence in sentences:
            if len(buf) + len(sentence) + 1 <= size:
                buf = f"{buf} {sentence}".strip()
            else:
                if buf:
                    pieces.append(buf)
                buf = sentence
    if buf:
        pieces.append(buf)

    chunks = [pieces[0]] if pieces else []
    for prev, cur in zip(pieces, pieces[1:]):
        tail = _overlap_tail(prev, overlap)
        chunks.append(f"{tail} {cur}".strip() if tail else cur)
    return chunks


def _overlap_tail(text: str, overlap: int) -> str:
    """取上一块末尾的重叠内容，只保留完整句子；找不到句子边界就不加重叠。"""
    if overlap <= 0 or len(text) <= overlap:
        return ""
    tail = text[-overlap:]
    sentence_start = re.search(r"(?<=[.!?])\s+", tail)
    if not sentence_start:
        return ""
    return tail[sentence_start.end():].strip()


def build_knowledge_base(client: pyseekdb.Client, size: int = 300, overlap: int = 60):
    """把语料切块、算向量并写入 collection（已存在则重建）。"""
    if client.has_collection(COLLECTION):
        client.delete_collection(COLLECTION)
    collection = client.create_collection(COLLECTION)

    ids, documents, metadatas = [], [], []
    for doc_id, (title, text) in CORPUS.items():
        for index, chunk in enumerate(chunk_text(text, size=size, overlap=overlap)):
            ids.append(f"{doc_id}-c{index:02d}")
            documents.append(chunk)
            metadatas.append({"doc_id": doc_id, "doc_title": title, "chunk_index": index})
    collection.add(ids=ids, documents=documents, metadatas=metadatas)
    return collection


def retrieve(collection, question: str, k: int = TOP_K) -> list[dict]:
    """向量检索，返回按距离升序的命中列表。"""
    result = collection.query(
        query_texts=[question],
        n_results=k,
        include=["documents", "metadatas", "distances"],
    )
    hits = []
    for cid, doc, meta, dist in zip(
        result["ids"][0], result["documents"][0], result["metadatas"][0], result["distances"][0]
    ):
        hits.append(
            {
                "id": cid,
                "document": doc,
                "doc_id": meta["doc_id"],
                "doc_title": meta["doc_title"],
                "chunk_index": meta["chunk_index"],
                "distance": float(dist),
            }
        )
    return hits


def build_prompt(question: str, hits: list[dict]) -> tuple[str, str]:
    """把检索结果拼成带编号引用的 prompt。"""
    system = (
        "You are a retrieval augmented assistant. Answer using only the numbered context below. "
        "Cite the sources you use as [1], [2] and so on. If the context does not contain the "
        "answer, say that the knowledge base does not cover it."
    )
    blocks = [
        f"[{i}] source={hit['doc_id']} chunk={hit['chunk_index']}\n{hit['document']}"
        for i, hit in enumerate(hits, start=1)
    ]
    user = "Context:\n\n" + "\n\n".join(blocks) + f"\n\nQuestion: {question}\nAnswer:"
    return system, user


def call_llm(system: str, user: str) -> str:
    """调用 OpenAI 兼容的 chat/completions 接口。"""
    url = LLM_BASE_URL.rstrip("/") + "/chat/completions"
    payload = {
        "model": LLM_MODEL,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "temperature": 0.2,
    }
    headers = {"Authorization": f"Bearer {LLM_API_KEY}", "Content-Type": "application/json"}
    with httpx.Client(timeout=60) as client:
        resp = client.post(url, json=payload, headers=headers)
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"].strip()


def llm_configured() -> bool:
    return bool(LLM_BASE_URL and LLM_API_KEY and LLM_MODEL)


def mask_key(key: str) -> str:
    """打印配置时隐藏密钥，只保留前 6 位和后 4 位。"""
    if len(key) <= 12:
        return "***"
    return f"{key[:6]}...{key[-4:]}"


def offline_answer(question: str, hits: list[dict]) -> str:
    """离线兜底：按词重叠抽取句子，并补上相邻句作为上下文。"""
    tokens = {w for w in re.findall(r"[a-z0-9]+", question.lower()) if len(w) > 2}
    scored = []
    for i, hit in enumerate(hits, start=1):
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", hit["document"]) if s.strip()]
        for pos, sentence in enumerate(sentences):
            words = {w for w in re.findall(r"[a-z0-9]+", sentence.lower()) if len(w) > 2}
            score = len(tokens & words)
            if score:
                scored.append((score, i, pos, sentence, sentences))
    if not scored:
        return "The knowledge base does not cover this question."

    scored.sort(key=lambda item: (-item[0], item[1], item[2]))
    lines, used = [], set()
    for _, ref, pos, sentence, sentences in scored:
        for pos2 in (pos, pos + 1):  # 命中句 + 后一句，保证参数/条件等细节不丢
            if pos2 >= len(sentences) or (ref, pos2) in used:
                continue
            used.add((ref, pos2))
            lines.append(f"- {sentences[pos2]} [{ref}]")
            if len(lines) >= 4:
                break
        if len(lines) >= 4:
            break
    return "Answer extracted from the knowledge base:\n" + "\n".join(lines)


def generate_answer(question: str, hits: list[dict]) -> tuple[str, str, str]:
    """返回（答案, 生成方式, prompt 预览）；无 API 配置或调用失败时回退离线生成。"""
    system, user = build_prompt(question, hits)
    prompt_preview = f"[system]\n{system}\n\n[user]\n{user}"
    if not llm_configured():
        return offline_answer(question, hits), "offline-template", prompt_preview
    try:
        return call_llm(system, user), f"llm({LLM_MODEL})", prompt_preview
    except Exception as exc:  # 接口不可用时保证实验能跑完
        answer = offline_answer(question, hits)
        return f"{answer}\n(LLM 调用失败，已回退离线生成：{exc})", "offline-fallback", prompt_preview


def title(text: str) -> None:
    print("\n" + "=" * 78)
    print(text)
    print("=" * 78)


def step(text: str) -> None:
    print(f"\n--- {text} ---")
