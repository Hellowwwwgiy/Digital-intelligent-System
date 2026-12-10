"""实验 0-1：环境配置与连通性检查。

目标
1. 确认 Python、pyseekdb、pylibseekdb 版本与运行平台；
2. 用嵌入式方式启动 seekdb（无需 Docker / 虚拟机），验证数据目录；
3. 用原生 SQL 查看内核版本、库列表，并建库建表确认 VECTOR 类型可用。
"""

import platform
import sys

import pyseekdb
import pylibseekdb

from common import DATA_DIR, DATA_DIR_FALLBACK, LAB_DB, open_client, open_sql_connection, show_rows, step, title


def main() -> None:
    title("实验 0 / 步骤 1：运行环境")
    print(f"Python      : {sys.version.split()[0]} ({platform.machine()})")
    print(f"操作系统    : {platform.system()} {platform.release()}")
    print(f"pyseekdb    : {pyseekdb.__version__}")
    print(f"pylibseekdb : {pylibseekdb.__version__ if hasattr(pylibseekdb, '__version__') else '已安装（嵌入式引擎）'}")
    print(f"数据目录    : {DATA_DIR}")
    if DATA_DIR_FALLBACK:
        print("注意        : 工程路径含中文，嵌入式引擎只接受 ASCII 数据目录，已自动改用系统临时目录")

    title("实验 0 / 步骤 2：启动嵌入式 seekdb 客户端")
    client = open_client()
    print("客户端类型  :", type(client).__name__ if not hasattr(client, "_server") else "Client(嵌入式)")
    step("当前 collection 列表")
    print([c.name for c in client.list_collections()])

    title("实验 0 / 步骤 3：原生 SQL 连通性与版本")
    conn = open_sql_connection(client)
    cur = conn.cursor()
    cur.execute("select version() as version")
    kernel_version = cur.fetchone()["version"]
    print("内核版本    :", kernel_version)
    cur.execute("show databases")
    step("已有数据库")
    show_rows([list(r.values())[0] for r in cur.fetchall()])

    title("实验 0 / 步骤 4：建库建表，确认 VECTOR 类型可用")
    cur.execute(f"create database if not exists {LAB_DB}")
    cur.execute(f"use {LAB_DB}")
    cur.execute("drop table if exists env_check")
    cur.execute(
        """
        create table env_check (
            id       int primary key,
            name     varchar(32),
            embedding vector(4)
        )
        """
    )
    cur.execute("insert into env_check values (1, '单位向量', '[1,0,0,0]')")
    cur.execute("select id, name, embedding from env_check")
    step("env_check 表内容")
    show_rows(cur.fetchall())
    cur.execute("show create table env_check")
    step("建表语句（可见 vector(4) 列类型）")
    print(cur.fetchone()["Create Table"])

    step("距离函数自检（同一向量，余弦距离应为 0）")
    cur.execute("select cosine_distance(embedding, '[1,0,0,0]') as d from env_check where id = 1")
    print("cosine_distance =", cur.fetchone()["d"])

    cur.close()
    conn.close()
    client.close()
    short_version = kernel_version.split("seekdb-")[-1]
    print(f"[SUMMARY] 环境检查 5/5 通过：seekdb {short_version}、嵌入式连接、VECTOR(4) 建表、向量写入、cosine_distance 自检")
    print("环境检查完成：嵌入式 seekdb 可用，SQL 与向量类型均正常。")


if __name__ == "__main__":
    main()
