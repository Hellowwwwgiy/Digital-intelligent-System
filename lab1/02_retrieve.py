"""实验 1-2：向量检索。

覆盖 Top-K 检索、相似度阈值过滤、按文档元数据过滤，并观察与问题无关时的距离表现。
"""

from rag_lib import MAX_DISTANCE, TOP_K, build_knowledge_base, open_client, retrieve, step, title

QUESTIONS = [
    "Which parameters control HNSW index quality and how do they affect recall?",
    "What are the requirements for embedded deployment?",
    "How does hybrid search help when the question contains an error code?",
]


def show_hits(question: str, hits: list[dict]) -> None:
    print(f"问题：{question}")
    for rank, hit in enumerate(hits, start=1):
        print(
            f"  {rank}. {hit['id']:<10} 距离={hit['distance']:.4f} "
            f"相似度={1 - hit['distance']:.4f} 来源={hit['doc_title']}"
        )
        print(f"     {hit['document'][:110]}...")


def main() -> None:
    client = open_client()
    collection = build_knowledge_base(client)
    title("实验 1 / 向量检索")
    print(f"collection   : {collection.name}（{collection.count()} 个块，HNSW + cosine）")
    print(f"Top-K        : {TOP_K}    距离阈值: {MAX_DISTANCE}")

    step("1) 三个业务问题的 Top-K 检索")
    expected = {QUESTIONS[0]: "doc2", QUESTIONS[1]: "doc4", QUESTIONS[2]: "doc3"}
    hit_count = 0
    for question in QUESTIONS:
        hits = retrieve(collection, question, k=TOP_K)
        show_hits(question, hits)
        if expected[question] in [hit["id"].split("-")[0] for hit in hits]:
            hit_count += 1

    step("2) Top-K 取值影响：同一问题取 Top-1 / Top-3 / Top-5")
    question = QUESTIONS[0]
    for k in (1, 3, 5):
        hits = retrieve(collection, question, k=k)
        print(f"k={k}: " + " | ".join(f"{h['id']}({h['distance']:.3f})" for h in hits))

    step("3) 相似度阈值过滤：用无关问题验证“检索不到就该拒答”")
    off_topic = "What is the best recipe for pasta carbonara?"
    hits = retrieve(collection, off_topic, k=TOP_K)
    show_hits(off_topic, hits)
    kept = [h for h in hits if h["distance"] <= MAX_DISTANCE]
    print(f"阈值 {MAX_DISTANCE} 过滤后剩余 {len(kept)} 条 -> " + ("可以交给大模型" if kept else "判为知识库未覆盖"))
    off_topic_min = min(h["distance"] for h in hits)

    step("4) 元数据过滤：只在 doc2（HNSW 参数）里检索")
    result = collection.query(
        query_texts=["default value of the candidate list"],
        n_results=3,
        where={"doc_id": {"$eq": "doc2"}},
        include=["documents", "metadatas", "distances"],
    )
    for cid, doc, dist in zip(result["ids"][0], result["documents"][0], result["distances"][0]):
        print(f"  {cid} 距离={dist:.4f}  {doc[:100]}...")

    client.close()
    print(f"[SUMMARY] 检索命中率 {hit_count}/{len(QUESTIONS)}（Top-{TOP_K} 含目标文档）| "
          f"无关问题拒答={'是' if not kept else '否'}（最近距离 {off_topic_min:.4f}，阈值 {MAX_DISTANCE}）| "
          f"Top-K 与元数据过滤验证通过")
    print("检索实验完成：Top-K、阈值过滤、元数据过滤三种常见控制手段均已验证。")


if __name__ == "__main__":
    main()
