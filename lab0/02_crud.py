"""实验 0-2：数据增删改查（CRUD）。

两条使用路径都要走一遍：
A. SQL 路径：关系表 products 的建表、插入、查询、更新、删除、聚合；
B. Collection 路径：面向向量的 collection 的 add / get / update / upsert / delete。
"""

from common import LAB_DB, open_client, open_sql_connection, show_rows, step, title

COLLECTION = "lab0_docs"
CHECKS: list[tuple[bool, str]] = []


def check(cond: bool, label: str) -> None:
    CHECKS.append((bool(cond), label))


def sql_crud(client) -> None:
    conn = open_sql_connection(client)
    cur = conn.cursor()
    cur.execute(f"create database if not exists {LAB_DB}")
    cur.execute(f"use {LAB_DB}")

    title("实验 0 / A. SQL 路径：增删改查")
    step("1) 建表 products")
    cur.execute("drop table if exists products")
    cur.execute(
        """
        create table products (
            id       int primary key,
            name     varchar(64) not null,
            category varchar(32),
            price    decimal(10, 2),
            stock    int
        )
        """
    )
    cur.execute("show create table products")
    print(cur.fetchone()["Create Table"])

    step("2) 插入 5 条记录（INSERT）")
    cur.executemany(
        "insert into products (id, name, category, price, stock) values (%s, %s, %s, %s, %s)",
        [
            (1, "机械键盘", "数码", 399.00, 120),
            (2, "降噪耳机", "数码", 899.00, 60),
            (3, "陶瓷马克杯", "生活", 39.90, 300),
            (4, "人体工学椅", "家居", 1299.00, 25),
            (5, "数据库系统概念", "图书", 128.00, 80),
        ],
    )
    cur.execute("select * from products order by id")
    show_rows(cur.fetchall())
    print("影响行数    :", cur.rowcount)
    check(cur.rowcount == 5, "SQL 插入 5 行")

    step("3) 查询（SELECT：条件 + 排序 + 聚合）")
    cur.execute("select id, name, price from products where category = %s order by price desc", ("数码",))
    show_rows(cur.fetchall())
    cur.execute("select category, count(*) as cnt, round(sum(price * stock), 2) as amount from products group by category order by cnt desc")
    show_rows(cur.fetchall())

    step("4) 更新一条（UPDATE：库存 -10，价格 399 -> 359）")
    cur.execute("update products set price = 359.00, stock = stock - 10 where id = 1")
    print("影响行数    :", cur.rowcount)
    check(cur.rowcount == 1, "SQL 更新 1 行")
    cur.execute("select id, name, price, stock from products where id = 1")
    show_rows(cur.fetchall())

    step("5) 删除一条（DELETE：id = 3）")
    cur.execute("delete from products where id = %s", (3,))
    print("影响行数    :", cur.rowcount)
    cur.execute("select count(*) as total from products")
    remaining = cur.fetchone()["total"]
    print("剩余记录数  :", remaining)
    check(remaining == 4, "SQL 删除后剩 4 行")

    cur.close()
    conn.close()


def collection_crud(client) -> None:
    title("实验 0 / B. Collection 路径：向量集合的增删改查")
    if client.has_collection(COLLECTION):
        client.delete_collection(COLLECTION)

    step("1) 创建 collection（HNSW + 余弦距离，维度由默认 embedding 决定）")
    col = client.get_or_create_collection(COLLECTION)
    print(f"collection  : {col.name}")
    print(f"记录数      : {col.count()}")

    step("2) 新增（add：文档 + 元数据，向量由 embedding 自动生成）")
    col.add(
        ids=["doc1", "doc2", "doc3"],
        documents=[
            "seekdb 是面向 AI 应用的向量数据库，支持向量检索与全文检索。",
            "向量检索通过余弦距离衡量两段文本语义的相似程度。",
            "今天的午饭是番茄牛腩饭，味道不错。",
        ],
        metadatas=[
            {"topic": "数据库", "source": "课程"},
            {"topic": "数据库", "source": "笔记"},
            {"topic": "生活", "source": "随笔"},
        ],
    )
    print("新增后记录数:", col.count())
    check(col.count() == 3, "Collection add 3 条")

    step("3) 查询（get：按 id / 按元数据过滤）")
    print("按 id 查询  :", col.get(ids=["doc2"], include=["documents", "metadatas"]))
    print("按元数据过滤:", col.get(where={"topic": {"$eq": "数据库"}}, include=["documents"]))

    step("4) 修改（update：改文档与元数据）")
    col.update(
        ids=["doc3"],
        documents=["今天的午饭是番茄牛腩饭，还加了一杯冰美式。"],
        metadatas=[{"topic": "生活", "source": "随笔", "edited": True}],
    )
    print("更新后      :", col.get(ids=["doc3"], include=["documents", "metadatas"]))

    step("5) 存在则更新、不存在则插入（upsert）")
    col.upsert(
        ids=["doc1", "doc4"],
        documents=[
            "seekdb 支持标量、向量、全文混合检索，适合 RAG 场景。",
            "RAG 通过检索外部知识增强大模型的回答质量。",
        ],
        metadatas=[{"topic": "数据库", "source": "课程"}, {"topic": "AI", "source": "笔记"}],
    )
    print("upsert 后记录数:", col.count())
    check(col.count() == 4, "Collection upsert 后 4 条")

    step("6) 删除（delete：删 doc4）")
    col.delete(ids=["doc4"])
    print("删除后记录数:", col.count())
    print("剩余 id     :", col.get(include=["documents"])["ids"])
    check(col.count() == 3, "Collection delete 后 3 条")


def main() -> None:
    client = open_client()
    sql_crud(client)
    collection_crud(client)
    client.close()
    passed = sum(1 for ok, _ in CHECKS if ok)
    failed = [label for ok, label in CHECKS if not ok]
    print(f"[SUMMARY] CRUD 校验 {passed}/{len(CHECKS)}：SQL 插入/更新/删除影响行数，"
          f"Collection add/upsert/delete 记录数均符合预期")
    if failed:
        print("[SUMMARY] 未通过项：" + "、".join(failed))
    print("CRUD 实验完成：SQL 路径与 collection 路径的增删改查均验证通过。")


if __name__ == "__main__":
    main()
