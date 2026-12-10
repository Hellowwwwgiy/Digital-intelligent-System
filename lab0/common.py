"""实验 0 公共配置：数据目录、数据库名，以及嵌入式 seekdb 的连接辅助函数。"""

import os
import tempfile
from pathlib import Path

import pymysql
import pyseekdb
import pylibseekdb
from pymysql.cursors import DictCursor

BASE_DIR = Path(__file__).resolve().parent  # lab0/
PROJECT_DIR = BASE_DIR.parent  # 工程根目录
DB_NAME = "test"  # 默认库，collection 元数据表放在这里
LAB_DB = "lab0"  # 实验用关系库


def _resolve_data_dir() -> tuple[Path, bool]:
    """确定嵌入式数据目录。

    嵌入式引擎（pylibseekdb）只接受 ASCII 路径，工程目录含中文时
    打开实例会报 seekdb_open failed，因此退回到系统临时目录。
    """
    override = os.environ.get("SEEKDB_LAB_DATA")
    if override:
        return Path(override), False
    local = PROJECT_DIR / "seekdb_data"
    if str(local).isascii():
        return local, False
    return Path(tempfile.gettempdir()) / "seekdb_lab0_data", True


DATA_DIR, DATA_DIR_FALLBACK = _resolve_data_dir()


def open_client(database: str = DB_NAME) -> pyseekdb.Client:
    """打开嵌入式 seekdb 客户端；首次调用会在 DATA_DIR 初始化实例。"""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    return pyseekdb.Client(path=str(DATA_DIR), database=database)


def open_sql_connection(client: pyseekdb.Client, database: str = DB_NAME) -> pymysql.Connection:
    """复用已开启的嵌入式实例，通过它的 MySQL 端点执行原生 SQL。"""
    client._server.get_raw_connection()  # 触发嵌入式实例初始化，之后才能取到端点端口
    opts = dict(pylibseekdb.connection_options())
    conn = pymysql.connect(
        database=database,
        autocommit=True,
        charset="utf8mb4",
        cursorclass=DictCursor,
        **opts,
    )
    # 建向量索引等 DDL 偶尔超过默认 10s，放宽到 60s 避免演示被超时打断
    with conn.cursor() as cur:
        cur.execute("set session ob_query_timeout = 60000000")
    return conn


def title(text: str) -> None:
    print("\n" + "=" * 78)
    print(text)
    print("=" * 78)


def step(text: str) -> None:
    print(f"\n--- {text} ---")


def show_rows(rows, limit: int = 20) -> None:
    if not rows:
        print("（无数据）")
        return
    for row in rows[:limit]:
        print(row)
    if len(rows) > limit:
        print(f"... 共 {len(rows)} 行，仅显示前 {limit} 行")
