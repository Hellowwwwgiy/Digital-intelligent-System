"""实验 2 数据层：配置加载、seekdb 连接、建表与种子数据。"""

import hashlib
import os
import tempfile
from pathlib import Path

import pymysql
import pyseekdb
import pylibseekdb
from pymysql.cursors import DictCursor

BASE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BASE_DIR.parent

DB_NAME = "test"  # collection 元数据所在库
APP_DB = "lab2"  # 业务库
COLLECTION = "lab2_chunks"


def load_dotenv() -> None:
    """加载工程根目录或 lab2 下的 .env，不覆盖已有环境变量。"""
    for candidate in (BASE_DIR / ".env", PROJECT_DIR / ".env"):
        if not candidate.is_file():
            continue
        for line in candidate.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def resolve_data_dir() -> Path:
    """嵌入式引擎只接受 ASCII 数据目录，工程路径含中文时退回临时目录。"""
    override = os.environ.get("SEEKDB_LAB_DATA")
    if override:
        return Path(override)
    local = PROJECT_DIR / "seekdb_data"
    if str(local).isascii():
        return local
    return Path(tempfile.gettempdir()) / "seekdb_lab0_data"


load_dotenv()
DATA_DIR = resolve_data_dir()


def open_client(database: str = DB_NAME) -> pyseekdb.Client:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    return pyseekdb.Client(path=str(DATA_DIR), database=database)


def open_sql(client: pyseekdb.Client, database: str | None = None) -> pymysql.Connection:
    client._server.get_raw_connection()  # 触发嵌入式实例初始化
    opts = dict(pylibseekdb.connection_options())
    conn = pymysql.connect(
        database=database or APP_DB,
        autocommit=True,
        charset="utf8mb4",
        cursorclass=DictCursor,
        **opts,
    )
    with conn.cursor() as cur:
        cur.execute("set session ob_query_timeout = 60000000")
    return conn


def hash_password(username: str, password: str) -> str:
    return hashlib.sha256(f"{username}:{password}".encode("utf-8")).hexdigest()


DDL = [
    """drop table if exists qa_logs""",
    """drop table if exists chunks""",
    """drop table if exists materials""",
    """drop table if exists enrollments""",
    """drop table if exists courses""",
    """drop table if exists users""",
    """create table users (
        id            int primary key,
        username      varchar(32) not null,
        password_hash varchar(64) not null,
        display_name  varchar(32) not null,
        role          varchar(8)  not null,
        unique key uk_users_username (username)
    )""",
    """create table courses (
        id          int primary key,
        code        varchar(16)  not null,
        title       varchar(128) not null,
        teacher_id  int          not null,
        capacity    int          not null,
        description varchar(255),
        unique key uk_courses_code (code),
        constraint fk_courses_teacher foreign key (teacher_id) references users (id)
    )""",
    """create table enrollments (
        course_id  int not null,
        student_id int not null,
        status     varchar(8) not null default 'active',
        primary key (course_id, student_id),
        key idx_enrollments_student (student_id),
        constraint fk_enrollments_course foreign key (course_id) references courses (id),
        constraint fk_enrollments_student foreign key (student_id) references users (id)
    )""",
    """create table materials (
        id         int primary key,
        course_id  int not null,
        owner_id   int not null,
        visibility varchar(8)  not null,
        title      varchar(128) not null,
        file_name  varchar(160) not null,
        file_path  varchar(300) not null,
        file_type  varchar(16) not null,
        size_kb    int not null,
        content    string,
        created_at timestamp default current_timestamp,
        key idx_materials_course_vis (course_id, visibility),
        key idx_materials_owner (owner_id),
        constraint fk_materials_course foreign key (course_id) references courses (id),
        constraint fk_materials_owner foreign key (owner_id) references users (id)
    )""",
    """create table chunks (
        id          varchar(64) primary key,
        material_id int not null,
        course_id   int not null,
        owner_id    int not null,
        visibility  varchar(8) not null,
        chunk_index int not null,
        content     string,
        key idx_chunks_material (material_id),
        key idx_chunks_course_vis (course_id, visibility),
        constraint fk_chunks_material foreign key (material_id) references materials (id)
    )""",
    """create table qa_logs (
        id         int primary key,
        course_id  int,
        student_id int,
        question   string,
        answer     string,
        citations  json,
        backend    varchar(32),
        created_at timestamp default current_timestamp,
        key idx_qa_logs_student (student_id)
    )""",
]


def reset_schema(conn) -> None:
    cur = conn.cursor()
    cur.execute(f"create database if not exists {APP_DB}")
    cur.execute(f"use {APP_DB}")
    for statement in DDL:
        cur.execute(statement)
    cur.close()


# ------------------------- 种子数据（英文语料） -------------------------
USERS = [
    (1, "t_zhang", "zhang", "Prof. Zhang", "teacher"),
    (2, "t_li", "li", "Prof. Li", "teacher"),
    (3, "s_ann", "ann", "Ann", "student"),
    (4, "s_bob", "bob", "Bob", "student"),
    (5, "s_cara", "cara", "Cara", "student"),
]

COURSES = [
    (1, "CS301", "Database Systems", 1, 2, "Normalization, indexing and transactions"),
    (2, "CS302", "Information Retrieval", 2, 30, "Vector search and retrieval augmented generation"),
    (3, "CS303", "Research Seminar", 1, 1, "Weekly reading group"),
]

ENROLLMENTS = [
    (1, 3, "active"),  # Ann 选 CS301，恰好占满容量 2
    (1, 4, "active"),  # Bob 选 CS301
    (2, 4, "active"),  # Bob 选 CS302
]

def seed(conn) -> None:
    cur = conn.cursor()
    cur.execute(f"use {APP_DB}")
    for uid, username, password, display_name, role in USERS:
        cur.execute(
            "insert into users (id, username, password_hash, display_name, role) values (%s,%s,%s,%s,%s)",
            (uid, username, hash_password(username, password), display_name, role),
        )
    for cid, code, title, teacher_id, capacity, description in COURSES:
        cur.execute(
            "insert into courses (id, code, title, teacher_id, capacity, description) values (%s,%s,%s,%s,%s,%s)",
            (cid, code, title, teacher_id, capacity, description),
        )
    for course_id, student_id, status in ENROLLMENTS:
        cur.execute(
            "insert into enrollments (course_id, student_id, status) values (%s,%s,%s)",
            (course_id, student_id, status),
        )
    cur.close()
