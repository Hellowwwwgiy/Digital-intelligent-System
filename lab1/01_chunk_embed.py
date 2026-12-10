"""实验 1-1：文本切块与 Embedding 入库。

流程：原始文档 -> 按段落/句子切块（带 overlap）-> 逐块生成 384 维向量 -> 写入 seekdb collection。
"""

from rag_lib import CORPUS, chunk_text, open_client, build_knowledge_base, step, title


def main() -> None:
    title("实验 1 / 步骤 1：文本切块")
    print(f"语料文档数   : {len(CORPUS)}")
    for doc_id, (doc_title, text) in CORPUS.items():
        chunks = chunk_text(text, size=300, overlap=60)
        print(f"{doc_id} {doc_title:<32} 原文 {len(text):>4} 字符 -> {len(chunks)} 块")

    step("切块结果示例（doc2，size=300，overlap=60）")
    for index, chunk in enumerate(chunk_text(CORPUS["doc2"][1], size=300, overlap=60)):
        print(f"chunk[{index}] 长度={len(chunk)}")
        print(f"  {chunk[:150]}...")

    step("切块参数对比（size 越小块越多，overlap 负责保住边界信息）")
    param_totals = {}
    for size, overlap in ((200, 40), (300, 60), (500, 100)):
        total = sum(len(chunk_text(text, size, overlap)) for _, text in CORPUS.values())
        param_totals[size] = total
        print(f"size={size:<3} overlap={overlap:<3} -> 总块数 {total}")

    title("实验 1 / 步骤 2：Embedding 入库")
    client = open_client()
    collection = build_knowledge_base(client)
    print(f"collection   : {collection.name}")
    print(f"入库块数     : {collection.count()}")

    step("向量维度与取值（all-MiniLM-L6-v2，384 维）")
    sample = collection.get(ids=["doc2-c01"], include=["documents", "embeddings", "metadatas"])
    vector = sample["embeddings"][0]
    print("块 id        :", sample["ids"][0])
    print("块内容       :", sample["documents"][0][:120], "...")
    print("元数据       :", sample["metadatas"][0])
    print("向量维度     :", len(vector))
    print("前 6 维取值  :", [round(v, 4) for v in vector[:6]])

    title("实验 1 / 步骤 3：入库自检（向量检索是否能命中相关块）")
    result = collection.query(
        query_texts=["which parameter improves HNSW recall at query time"],
        n_results=3,
        include=["documents", "metadatas", "distances"],
    )
    for rank, (cid, doc, dist) in enumerate(
        zip(result["ids"][0], result["documents"][0], result["distances"][0]), start=1
    ):
        print(f"{rank}. {cid} 距离={dist:.4f}  {doc[:90]}...")
    top_id = result["ids"][0][0]
    top_dist = result["distances"][0][0]

    client.close()
    print(f"[SUMMARY] 切块 {len(CORPUS)} 篇 -> {param_totals[300]} 块（size=300/overlap=60）| "
          f"参数对比 200->{param_totals[200]} 块、500->{param_totals[500]} 块 | "
          f"向量维度 {len(vector)} | 入库 {collection.count()} 块 | 自检 Top-1={top_id}（距离 {top_dist:.4f}）")
    print("切块与 Embedding 完成：后续实验直接复用 collection lab1_rag_chunks。")


if __name__ == "__main__":
    main()
