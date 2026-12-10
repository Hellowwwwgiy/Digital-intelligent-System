"""实验 0-3：简单向量检索。

内容
1. 把一段中文语料写入 collection，向量由内置 embedding 模型自动生成；
2. 用自然语言查询做 Top-K 相似检索，观察距离与相似度；
3. 元数据过滤 + 语义检索组合使用；
4. 对比余弦距离（cosine）与欧氏距离（l2）两种度量；
5. 回到 SQL 层：手写 4 维向量，验证暴力检索与 HNSW 向量索引的执行计划差异。
"""

from pyseekdb import HNSWConfiguration

from common import LAB_DB, open_client, open_sql_connection, show_rows, step, title

DOCS = [
    ("k1", "seekdb is an AI-native database that supports vector and full-text indexing.", "数据库"),
    ("k2", "Vector search measures semantic similarity between texts with cosine distance.", "数据库"),
    ("k3", "HNSW is an approximate nearest neighbor index that trades a little accuracy for speed.", "数据库"),
    ("k4", "RAG retrieves relevant snippets from a knowledge base before the LLM writes an answer.", "AI"),
    ("k5", "A large language model has a limited context window, so retrieval reduces the pressure.", "AI"),
    ("k6", "An embedded database runs the engine inside the application process, which is easy to deploy.", "数据库"),
    ("k7", "Mechanical keyboards use linear, tactile or silent switches.", "数码"),
    ("k8", "Noise cancelling headphones cancel ambient noise with inverted sound waves.", "数码"),
    ("k9", "An SSD has much lower random read latency than a hard disk.", "数码"),
    ("k10", "To cook beef stew you should simmer the beef until it becomes tender.", "生活"),
    ("k11", "Bring enough water and sunscreen when hiking on the weekend.", "生活"),
    ("k12", "The half-life of caffeine is about five hours.", "生活"),
    ("k13", "The relational model represents entities as tables and relationships as keys.", "课程"),
    ("k14", "The ACID properties of transactions guarantee consistency and reliability.", "课程"),
    ("k15", "SQL group by aggregates rows, and having filters the grouped result.", "课程"),
]

QUERY = "How to build a knowledge base question answering system with vector search"
COLLECTION = "lab0_kb_cosine"


def build_collection(client, name: str, distance: str):
    if client.has_collection(name):
        client.delete_collection(name)
    col = client.create_collection(
        name,
        configuration=HNSWConfiguration(dimension=384, distance=distance),
    )
    col.add(
        ids=[d[0] for d in DOCS],
        documents=[d[1] for d in DOCS],
        metadatas=[{"category": d[2]} for d in DOCS],
    )
    return col


def print_hits(result, note: str = "") -> None:
    """把 query 结果按 序号/距离/相似度/文档 打印出来。"""
    if note:
        print(note)
    ids = result["ids"][0]
    docs = result["documents"][0]
    metas = result["metadatas"][0]
    dists = result["distances"][0]
    for rank, (i, doc, meta, dist) in enumerate(zip(ids, docs, metas, dists), start=1):
        print(f"  {rank}. id={i:<4} 距离={dist:.4f} 相似度={1 - dist:.4f} 类别={meta['category']}")
        print(f"     {doc}")


def collection_search(client) -> None:
    title("实验 0 / A. Collection 路径：语义检索")
    step("1) 写入 15 条英文语料（向量由内置 all-MiniLM-L6-v2 自动生成）")
    print("说明：内置模型是英文模型，中文语料的相似度排序不可靠；中文场景可替换 embedding_function。")
    col = build_collection(client, COLLECTION, "cosine")
    print("collection   :", col.name)
    print("记录数       :", col.count())

    step("2) Top-3 语义检索（余弦距离，距离越小越相似）")
    result = col.query(query_texts=[QUERY], n_results=3, include=["documents", "metadatas", "distances"])
    print("查询文本     :", QUERY)
    print_hits(result)
    cos_top = result["ids"][0][0]
    cos_top_dist = result["distances"][0][0]

    step("3) 元数据过滤 + 语义检索（只在“数码”类里找）")
    result = col.query(
        query_texts=["I want a quiet pair of headphones"],
        n_results=3,
        where={"category": {"$eq": "数码"}},
        include=["documents", "metadatas", "distances"],
    )
    print("查询文本     : I want a quiet pair of headphones（where category=数码）")
    print_hits(result)

    step("4) 批量查询（一次提交两条查询）")
    result = col.query(
        query_texts=["ACID properties of a transaction", "weekend outdoor activity"],
        n_results=2,
        include=["documents", "distances"],
    )
    for text, ids, docs, dists in zip(
        ["ACID properties of a transaction", "weekend outdoor activity"],
        result["ids"],
        result["documents"],
        result["distances"],
    ):
        print(f"查询：{text}")
        for i, doc, dist in zip(ids, docs, dists):
            print(f"  {i} 距离={dist:.4f}  {doc}")

    step("5) 距离度量对比：同一语料分别建 cosine / l2 两个 collection")
    col_l2 = build_collection(client, "lab0_kb_l2", "l2")
    rankings = {}
    for c, label in ((col, "cosine"), (col_l2, "l2    ")):
        result = c.query(query_texts=[QUERY], n_results=3, include=["documents", "distances"])
        rankings[label.strip()] = result["ids"][0]
        print(f"[{label}] 查询：{QUERY}")
        for i, doc, dist in zip(result["ids"][0], result["documents"][0], result["distances"][0]):
            print(f"  {i} 距离={dist:.4f}  {doc}")

    print("\n说明：余弦距离看方向差异，适合文本语义；L2 距离同时受方向和长度影响，")
    print("      同一批 384 维文本向量上两者排序可能不同，选度量要和业务数据匹配。")
    return cos_top, cos_top_dist, rankings["cosine"] != rankings["l2"]


def sql_search(client) -> None:
    title("实验 0 / B. SQL 路径：4 维向量与执行计划")
    conn = open_sql_connection(client)
    cur = conn.cursor()
    cur.execute(f"use {LAB_DB}")

    step("1) 建表并插入 3 个 4 维向量")
    cur.execute("drop table if exists lab0_vec4")
    cur.execute("create table lab0_vec4 (id int primary key, label varchar(16), embedding vector(4))")
    cur.execute(
        """
        insert into lab0_vec4 values
            (1, '苹果', '[0.95,0.10,0.00,0.00]'),
            (2, '香蕉', '[0.05,0.95,0.10,0.00]'),
            (3, '数据库', '[0.00,0.00,0.10,0.95]')
        """
    )
    cur.execute("select id, label, embedding from lab0_vec4 order by id")
    show_rows(cur.fetchall())

    step("2) 暴力检索（无向量索引）：逐行计算余弦距离后排序")
    cur.execute(
        """
        select id, label, cosine_distance(embedding, '[0.90,0.15,0.00,0.00]') as dist
        from lab0_vec4
        order by dist
        limit 3
        """
    )
    print("查询向量 [0.90,0.15,0.00,0.00] 的 Top-3：")
    show_rows(cur.fetchall())

    step("3) 同一查询换度量：l2_distance / inner_product")
    cur.execute(
        """
        select id, label,
               l2_distance(embedding, '[0.90,0.15,0.00,0.00]') as l2,
               inner_product(embedding, '[0.90,0.15,0.00,0.00]') as ip
        from lab0_vec4
        order by l2
        """
    )
    show_rows(cur.fetchall())

    step("4) 建 HNSW 向量索引后走近似检索（APPROXIMATE）")
    cur.execute("create vector index idx_lab0_vec4 on lab0_vec4(embedding) with (distance=cosine, type=hnsw)")
    cur.execute(
        """
        select id, label, cosine_distance(embedding, '[0.90,0.15,0.00,0.00]') as dist
        from lab0_vec4
        order by dist approximate
        limit 3
        """
    )
    show_rows(cur.fetchall())

    step("5) 对比执行计划：APPROXIMATE 走向量索引扫描")
    cur.execute(
        """
        explain select id from lab0_vec4
        order by cosine_distance(embedding, '[0.90,0.15,0.00,0.00]') approximate
        limit 3
        """
    )
    plan_lines = []
    for row in cur.fetchall():
        print(row["Query Plan"])
        plan_lines.append(row["Query Plan"])
    has_vector_scan = "VECTOR INDEX SCAN" in "\n".join(plan_lines).upper()

    cur.close()
    conn.close()
    print("\n结论：不加 APPROXIMATE 是精确暴力检索（结果一定最优但代价随行数线性增长）；")
    print("      加 APPROXIMATE 后计划变为 VECTOR INDEX SCAN，由 HNSW 索引做近似最近邻。")
    return has_vector_scan


if __name__ == "__main__":
    client = open_client()
    cos_top, cos_top_dist, metrics_differ = collection_search(client)
    has_vector_scan = sql_search(client)
    client.close()
    print(f"[SUMMARY] 语义检索 Top-1={cos_top}（距离 {cos_top_dist:.4f}）| "
          f"cosine 与 l2 排序差异={'是' if metrics_differ else '否'} | "
          f"向量索引计划={'VECTOR INDEX SCAN' if has_vector_scan else '全表扫描'}")
    print("向量检索实验完成。")
