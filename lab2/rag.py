"""实验 2 检索层：资料切块、向量索引、带权限过滤的检索、答案生成。"""

import os
import re

import httpx

from db import COLLECTION

CHUNK_SIZE = 300
CHUNK_OVERLAP = 60
TOP_K = 3
MAX_DISTANCE = 0.78

LLM_BASE_URL = os.environ.get("RAG_LLM_BASE_URL") or "https://api.deepseek.com/v1"
LLM_API_KEY = os.environ.get("RAG_LLM_API_KEY") or os.environ.get("DEEPSEEK_API_KEY", "")
LLM_MODEL = os.environ.get("RAG_LLM_MODEL") or "deepseek-chat"


# ------------------------------ 文本切块 ------------------------------
def _overlap_tail(text: str, overlap: int) -> str:
    if overlap <= 0 or len(text) <= overlap:
        return ""
    tail = text[-overlap:]
    match = re.search(r"(?<=[.!?])\s+", tail)
    return tail[match.end():].strip() if match else ""


def chunk_text(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    """段落优先、句子兜底切块，相邻块保留完整句子级重叠。"""
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    pieces, buf = [], ""
    for paragraph in paragraphs:
        if len(paragraph) <= size and len(buf) + len(paragraph) + 2 <= size:
            buf = f"{buf}\n\n{paragraph}" if buf else paragraph
            continue
        if buf:
            pieces.append(buf)
            buf = ""
        for sentence in re.split(r"(?<=[.!?])\s+", paragraph):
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


def material_chunk_ids(material_id: int, total: int) -> list[str]:
    return [f"m{material_id}-c{i:02d}" for i in range(total)]


# ------------------------------ 向量索引 ------------------------------
class ChunkIndex:
    """collection + chunks 表双写：向量负责检索，SQL 表负责计数与审计。"""

    def __init__(self, client, sql_conn):
        self.client = client
        self.sql = sql_conn
        if client.has_collection(COLLECTION):
            client.delete_collection(COLLECTION)
        self.collection = client.create_collection(COLLECTION)

    def add_material(self, material: dict) -> int:
        chunks = chunk_text(material["content"])
        ids = material_chunk_ids(material["id"], len(chunks))
        metadatas = [
            {
                "material_id": material["id"],
                "course_id": material["course_id"],
                "owner_id": material["owner_id"],
                "visibility": material["visibility"],
                "title": material["title"],
            }
            for _ in chunks
        ]
        self.collection.add(ids=ids, documents=chunks, metadatas=metadatas)

        cur = self.sql.cursor()
        for index, (cid, chunk) in enumerate(zip(ids, chunks)):
            cur.execute(
                "insert into chunks (id, material_id, course_id, owner_id, visibility, chunk_index, content) "
                "values (%s,%s,%s,%s,%s,%s,%s)",
                (cid, material["id"], material["course_id"], material["owner_id"],
                 material["visibility"], index, chunk),
            )
        cur.close()
        return len(chunks)

    def delete_material(self, material_id: int) -> None:
        self.drop_material_vectors(material_id)
        cur = self.sql.cursor()
        cur.execute("delete from chunks where material_id = %s", (material_id,))
        cur.close()

    def drop_material_vectors(self, material_id: int) -> None:
        """删除该资料在 collection 中的全部向量（chunks 行已不存在时也能清理）。"""
        ids = self._ids_of_material(material_id)
        if not ids:
            rows = self.collection.get(where={"material_id": material_id})
            ids = list(rows.get("ids") or [])
        if ids:
            self.collection.delete(ids=ids)

    def update_metadata(self, material_id: int, visibility: str | None = None, title: str | None = None) -> None:
        """资料标题或可见性变化时同步向量元数据，保证引用展示与检索权限一致。"""
        if visibility is None and title is None:
            return
        ids = self._ids_of_material(material_id)
        if ids:
            rows = self.collection.get(ids=ids, include=["metadatas"])
            metadatas = []
            for meta in rows["metadatas"]:
                updated = dict(meta)
                if visibility is not None:
                    updated["visibility"] = visibility
                if title is not None:
                    updated["title"] = title
                metadatas.append(updated)
            self.collection.update(ids=ids, metadatas=metadatas)
        cur = self.sql.cursor()
        if visibility is not None:
            cur.execute("update chunks set visibility = %s where material_id = %s", (visibility, material_id))
        cur.close()

    def _ids_of_material(self, material_id: int) -> list[str]:
        cur = self.sql.cursor()
        cur.execute("select id from chunks where material_id = %s order by chunk_index", (material_id,))
        ids = [row["id"] for row in cur.fetchall()]
        cur.close()
        return ids

    # --------------------- 带权限过滤的检索（核心） ---------------------
    def search(self, course_id: int, student_id: int, question: str, k: int = TOP_K):
        """只检索两类块：本课程教师公开资料 + 该学生自己的私人资料。"""
        public = self.collection.query(
            query_texts=[question],
            n_results=k,
            where={"course_id": {"$eq": course_id}, "visibility": {"$eq": "course"}},
            include=["documents", "metadatas", "distances"],
        )
        private = self.collection.query(
            query_texts=[question],
            n_results=k,
            where={
                "course_id": {"$eq": course_id},
                "visibility": {"$eq": "private"},
                "owner_id": {"$eq": student_id},
            },
            include=["documents", "metadatas", "distances"],
        )
        hits = self._merge(public, private)
        hits.sort(key=lambda hit: hit["distance"])
        hits = hits[:k]

        cur = self.sql.cursor()
        cur.execute(
            "select count(*) as total, "
            "sum(case when visibility = 'course' or (visibility = 'private' and owner_id = %s) "
            "then 0 else 1 end) as blocked "
            "from chunks where course_id = %s",
            (student_id, course_id),
        )
        row = cur.fetchone()
        cur.close()
        return hits, int(row["blocked"] or 0)

    @staticmethod
    def _merge(public: dict, private: dict) -> list[dict]:
        hits = []
        for result in (public, private):
            for cid, doc, meta, dist in zip(
                result["ids"][0], result["documents"][0],
                result["metadatas"][0], result["distances"][0],
            ):
                hits.append(
                    {
                        "id": cid,
                        "content": doc,
                        "material_id": meta["material_id"],
                        "title": meta["title"],
                        "visibility": meta["visibility"],
                        "owner_id": meta["owner_id"],
                        "distance": float(dist),
                    }
                )
        return hits


# ------------------------------ 答案生成 ------------------------------
def build_prompt(question: str, hits: list[dict]) -> tuple[str, str]:
    system = (
        "You are a course assistant. Answer using only the numbered context. "
        "Cite sources as [1], [2]. Mention whether each source is a teacher slide or the "
        "student's own note. If the context is insufficient, say so."
    )
    blocks = [
        f"[{i}] title={hit['title']} visibility={hit['visibility']}\n{hit['content']}"
        for i, hit in enumerate(hits, start=1)
    ]
    return system, "Context:\n\n" + "\n\n".join(blocks) + f"\n\nQuestion: {question}\nAnswer:"


def call_llm(system: str, user: str) -> str:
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


def offline_answer(question: str, hits: list[dict]) -> str:
    tokens = {w for w in re.findall(r"[a-z0-9]+", question.lower()) if len(w) > 2}
    scored = []
    for i, hit in enumerate(hits, start=1):
        for sentence in re.split(r"(?<=[.!?])\s+", hit["content"]):
            words = {w for w in re.findall(r"[a-z0-9]+", sentence.lower()) if len(w) > 2}
            if tokens & words:
                scored.append((len(tokens & words), i, sentence.strip()))
    if not scored:
        return "The retrieved materials do not cover this question."
    scored.sort(key=lambda item: -item[0])
    return "Answer extracted from the selected materials:\n" + "\n".join(
        f"- {sentence} [{ref}]" for _, ref, sentence in scored[:3]
    )


def generate(question: str, hits: list[dict]) -> tuple[str, str]:
    system, user = build_prompt(question, hits)
    if not LLM_API_KEY:
        return offline_answer(question, hits), "offline-template"
    try:
        return call_llm(system, user), f"llm({LLM_MODEL})"
    except Exception as exc:  # 接口异常不影响业务演示
        return f"{offline_answer(question, hits)}\n(LLM 调用失败，已回退离线生成：{exc})", "offline-fallback"
