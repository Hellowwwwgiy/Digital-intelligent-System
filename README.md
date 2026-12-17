# 数据库系统综合实验：SeekDB 向量检索与 RAG 课程平台

围绕 OceanBase **seekdb** 完成的三个递进实验：向量数据库入门 → RAG 检索增强生成 → 带权限隔离的课程管理平台。三个实验共用一套嵌入式向量库，代码可在 Windows + Python 3.13 上直接运行；问答生成接入 DeepSeek（OpenAI 兼容接口），没有 key 时自动回退离线模板生成。

---

## 一、SeekDB 是什么

**seekdb** 是 OceanBase 推出的嵌入式向量数据库（本实验内核版本 `5.7.25-OceanBase seekdb-v1.4.1.0`）。它把关系型数据库与向量检索放在同一个引擎里：

- **协议与 SQL 兼容 MySQL**：可以用 `pymysql` 直接连接，执行 `create table` / `insert` / `select` / `join` / `group by`，事务、索引、约束等关系库能力照常使用。
- **原生 `VECTOR` 类型**：建表时可直接声明向量列，例如 `embedding vector(384)`，向量与业务字段存在同一张表里，不需要额外部署向量数据库、也不需要跨系统同步数据。
- **向量距离函数**：`cosine_distance()`、`l2_distance()` 等可直接写在 SQL 中，配合 `order by ... approximate` 触发向量索引（HNSW）的近似检索；不加 `approximate` 则是精确暴力扫描。
- **向量索引**：`create vector index idx on t(embedding) with (distance=cosine, type=hnsw)`，HNSW 参数如 `M`、`ef_construction`、`ef_search` 影响召回率与延迟。
- **pyseekdb SDK 的 Collection API**：除了写 SQL，还可以用 `create_collection` / `add` / `get` / `update` / `upsert` / `delete` / `query` 操作“文档 + 元数据 + 向量”集合；`query` 支持 `n_results` 与 `where` 元数据过滤，是实现**权限内检索**的关键。
- **嵌入式部署**：`pyseekdb.Client(path=...)` 无需 Docker、无需服务端进程，数据落在本地目录，随进程启动；自带默认 embedding 模型（`all-MiniLM-L6-v2`，384 维，英文），也可自定义 `embedding_function`。

两个使用入口贯穿全部实验：

```python
# 1) 嵌入客户端：本地目录 + 库名
import pyseekdb
client = pyseekdb.Client(path=r"C:\seekdb_lab0_data", database="test")

# 2) SQL 连接：与 MySQL 用法一致
import pymysql, pylibseekdb
client._server.get_raw_connection()
conn = pymysql.connect(database="test", autocommit=True, charset="utf8mb4", **pylibseekdb.connection_options())
```

---

## 二、目录结构

```
.
├── run_all.bat              # 一键运行三个实验（含虚拟环境初始化）
├── start_web.bat            # 启动课程平台 Web 前端
├── .env                     # LLM 配置（不入库，见 .gitignore）
├── .env.example             # 配置模板，复制为 .env 后填写密钥
├── .gitignore
├── sql/                     # 提交用 SQL：建表、种子数据、关键查询
│   ├── schema.sql           # 6 张表、6 个外键、唯一约束与 8 个二级索引
│   ├── seed.sql             # 用户/课程/选课初始化数据
│   └── queries.sql          # JOIN、聚合、权限视角、索引验证
├── docs/                    # 设计文档与测试材料
│   ├── er_diagram.png       # ER 图
│   └── 测试用例与结果.md     # 测试用例与实测结果
├── .screenshots/            # Web 操作截图（演示材料）
├── lab0/                    # 实验 0：环境配置与向量入门
│   ├── common.py            # 数据目录、连接、打印工具
│   ├── 01_env_setup.py      # 环境与连通性检查、VECTOR 类型验证
│   ├── 02_crud.py           # SQL + Collection 两条路径的增删改查
│   ├── 03_vector_search.py  # 语义检索、度量对比、执行计划
│   ├── run_all.py           # 运行本实验并写 lab0_run.log
│   └── requirements.txt
├── lab1/                    # 实验 1：RAG 检索增强生成
│   ├── rag_lib.py           # 语料、切块、检索、prompt、LLM 调用
│   ├── 01_chunk_embed.py    # 文本切块 + Embedding 入库
│   ├── 02_retrieve.py       # Top-K / 阈值 / 元数据过滤
│   ├── 03_rag_qa.py         # 端到端问答（带引用）
│   ├── run_all.py
│   └── requirements.txt
└── lab2/                    # 实验 2：课程管理与学习平台
    ├── db.py                # 建表 DDL、用户/课程/选课种子数据
    ├── files.py             # 真实课件生成、落盘、PDF/PPTX/DOCX 文本抽取
    ├── storage/             # 上传与演示文件的落盘目录（已 gitignore）
    ├── rag.py               # 切块、索引、带权限过滤的检索、答案生成
    ├── service.py           # 用户/课程/选课/资料/统计/问答业务与权限
    ├── demo.py              # 六幕端到端演示（含断言校验）
    ├── run_all.py
    ├── requirements.txt
    └── web/                 # Web 前端
        ├── app.py           # FastAPI 接口
        └── static/index.html # 单页应用（登录/课程/资料/问答/统计）
```

---

## 三、环境要求与快速开始

- Windows 10/11，Python 3.10+（开发环境 3.13），无需 Docker
- 依赖：`pyseekdb`、`pylibseekdb`、`httpx`、`fastapi`、`uvicorn`、`python-pptx`、`python-docx`、`reportlab`、`pypdf`、`python-multipart`
- 首次运行自动下载英文 embedding 模型 `all-MiniLM-L6-v2`（384 维），之后走本地缓存

```powershell
# 一键跑完三个实验（自动创建 .venv 并安装依赖）
.\run_all.bat

# 启动 Web 平台并打开浏览器
.\start_web.bat
```

单独运行：

```powershell
.\.venv\Scripts\python.exe lab0\run_all.py
.\.venv\Scripts\python.exe lab1\run_all.py
.\.venv\Scripts\python.exe lab2\run_all.py
```

结果分别写入 `lab0/lab0_run.log`、`lab1/lab1_run.log`、`lab2/lab2_run.log`。

控制台只打印每个实验的执行状态与**最终指标**（校验通过数、检索命中率、答案准确率、权限拦截数等），完整过程明细（SQL、检索距离、prompt、答案全文）写入对应的 `*_run.log`，避免刷屏。

---

## 四、实验 0：环境配置与向量入门

**目标**：跑通 seekdb 嵌入式实例，掌握两条数据访问路径（SQL 与 Collection），理解向量检索的基本概念。

### 4.1 `01_env_setup.py`：环境与连通性

1. 打印 Python、pyseekdb、pylibseekdb、seekdb 内核版本；
2. `pyseekdb.Client(path=..., database="test")` 启动嵌入式实例，`show databases` 验证连接；
3. 建一张带 `VECTOR(4)` 列的表，验证向量类型可用：

```sql
create table env_check (id int primary key, name varchar(32), embedding vector(4));
insert into env_check values (1, '单位向量', '[1,0,0,0]');
select cosine_distance(embedding, '[1,0,0,0]') as d from env_check where id = 1;
```

关键点：**向量就是普通列**，可以与业务字段混存、一起被 `where` 过滤，这是后面权限过滤能下沉到数据库的前提。

### 4.2 `02_crud.py`：两条路径的增删改查

- **SQL 路径**：在 `products` 表上演示 `insert`、`where` 条件查询、`group by` 聚合、`update`（影响行数）、`delete`；
- **Collection 路径**：用 SDK 演示 `add`（自动 embedding）→ `get` → `update` → `upsert` → `delete`，以及 `where={"topic": {"$eq": "数据库"}}` 的元数据过滤。

实验 0 中 Collection 记录数变化：add 3 条 → upsert 后 4 条 → delete 后 3 条；SQL 表插入 5 行，更新 1 行，删除后剩 4 行。两条路径操作的是同一个引擎，可在同一脚本里混用。

### 4.3 `03_vector_search.py`：语义检索与执行计划

1. 15 条英文语料入库，问 “How to build a knowledge base QA system with vector search”，Top-3 命中 k2（距离 0.4855）、k1（0.5377）、k4（0.6166）；
2. 同一语料对比 `cosine` 与 `l2`：Top-3 排序一致（k2 → k1 → k4），但数值尺度不同（余弦距离 0.4855、L2 距离 6.2049），说明度量影响的是距离分布与阈值设定，选度量要和业务数据匹配；
3. 元数据过滤、批量查询；
4. **SQL 层向量检索**：建 HNSW 向量索引后，`order by cosine_distance(embedding, ?) approximate` 的执行计划为 `VECTOR INDEX SCAN`；不加 `approximate` 时不走向量索引，按精确距离排序（实验数据量小，直接全表计算）。

结论：向量索引换的是“快而近似”，不是“精确但慢”，工程上要根据召回要求选择是否走 ANN。

### 4.4 实验中遇到的环境问题

- 嵌入式引擎**只接受 ASCII 数据目录**：工程路径含中文时报 `seekdb_open failed: code=-1`。脚本自动把数据目录退到 `%TEMP%\seekdb_lab0_data`，可用 `SEEKDB_LAB_DATA` 覆盖。
- 默认 embedding 是**英文模型**，中文语料相似度排序不可靠，因此语义检索与 RAG 语料统一使用英文；实验 0 的 CRUD 示例保留少量中文文本，仅用于演示元数据过滤，不参与相似度效果评估。

---

## 五、实验 1：RAG 检索增强生成

**目标**：实现“切块 → Embedding → 向量检索 → 带引用生成”的完整 RAG 链路，并处理“知识库没有答案”的情况。

### 5.1 为什么要 RAG

大模型的知识来自预训练语料，无法回答课程内部的课件与笔记；直接问还可能编造。RAG 的做法是先从知识库检索相关片段，再让模型**只根据这些片段**作答，并标注引用编号，实现可溯源。

### 5.2 四个阶段

| 阶段 | 实现 | 关键决策 |
|---|---|---|
| 切块 | 段落优先、句子兜底，相邻块保留句子级重叠 | `size=300`、`overlap=60`；重叠对齐到完整句子，避免半句截断 |
| Embedding | 默认 `all-MiniLM-L6-v2`，384 维，写入 collection | 一条文档对应多个 chunk，metadata 记录来源与序号 |
| 检索 | 问题向量化，`query(n_results=3)` 取 Top-K | 距离阈值 `0.75`，超过即判“知识库未覆盖” |
| 生成 | 拼 prompt：编号上下文 + 问题，要求只用上下文作答 | 引用 `[1] [2]`，答案后附来源清单 |

### 5.3 运行结果

- 5 篇文档（685–780 字符）在 `size=300/overlap=60` 下切出 16 块；参数对比：`size=200` → 25 块、`size=500` → 12 块，块越小定位越准但上下文越碎；
- 问 HNSW 参数时 Top-3 全部来自同一篇课件（0.5542 / 0.5763 / 0.7109），说明语义检索能聚合同主题内容；
- 无关问题 “pasta carbonara” 最近距离 0.8886 > 0.75，直接拒答，不调用大模型——**阈值是防止幻觉的第一道闸**；
- 4 个问题中 3 个生成带引用答案、1 个按阈值拒答。

### 5.4 两个工程细节

- prompt 中明确“如果上下文不足就直说”，避免模型用常识补充；
- 缺少 API key 或接口异常时回退离线模板生成（按词重叠抽取命中句），保证实验流程可复现。

---

## 六、实验 2：课程管理与学习平台

**目标**：在 seekdb 上实现课程/选课/资料管理，并把教师公共资料与学生个人资料结合起来做 RAG 问答；**权限必须在检索层生效**。

### 6.1 数据模型（6 张表）

| 表 | 作用 | 关键字段 |
|---|---|---|
| `users` | 教师、学生账号 | `role`（teacher/student）、`password_hash` |
| `courses` | 课程 | `teacher_id`、`capacity` |
| `enrollments` | 选课记录 | 主键 `(course_id, student_id)`，防重复选课 |
| `materials` | 资料（真实文件） | `course_id`、`owner_id`、`visibility`、`file_name`、`file_path`、`content`（抽取出的正文） |
| `chunks` | 文档分块 | `id`、`material_id`、`course_id`、`owner_id`、`visibility` |
| `qa_logs` | 问答记录 | 问题、答案、`citations` JSON、生成后端 |

`visibility` 三态：`course`（教师公开发布）、`draft`（教师草稿）、`private`（学生个人资料）。分块表冗余 `course_id/owner_id/visibility`，让权限过滤可以在向量库与 SQL 两侧同时成立。

#### ER 图（标准 Chen 表示法）

![ER 图](docs/er_diagram.png)

矩形为实体、菱形为联系、椭圆为属性，主键加下划线，双线矩形为弱实体（分块），双线菱形为弱实体标识联系（划分，分块对其全参与），1/N/M 为基数；下方标注了实体到关系表的映射，M:N 联系“选课”（带属性“状态”）对应 `enrollments` 表。图中保留主要业务属性，完整字段、外键与约束见下面的关系模式；`chunks` 物理主键为 `id`（`m{material_id}-c{序号}`），`qa_logs` 的课程/学生引用为逻辑联系（物理外键共 6 个，不含 `qa_logs`）。图为逻辑模型，下面再看关系表的物理关联：

```mermaid
erDiagram
    USERS ||--o{ COURSES : teaches
    USERS ||--o{ MATERIALS : owns
    USERS ||--o{ ENROLLMENTS : selects
    COURSES ||--o{ ENROLLMENTS : has
    COURSES ||--o{ MATERIALS : contains
    MATERIALS ||--o{ CHUNKS : splits
    USERS ||--o{ QA_LOGS : asks
```

#### 关系模式

- `users`(**id**, username UNIQUE, password_hash, display_name, role)
- `courses`(**id**, code UNIQUE, title, teacher_id → users.id, capacity, description)
- `enrollments`(**course_id → courses.id, student_id → users.id**, status)
- `materials`(**id**, course_id → courses.id, owner_id → users.id, visibility, title, file_name, file_path, file_type, size_kb, content, created_at)
- `chunks`(**id**, material_id → materials.id, course_id, owner_id, visibility, chunk_index, content)
- `qa_logs`(**id**, course_id, student_id, question, answer, citations, backend, created_at)

完整性约束：选课记录以 `(course_id, student_id)` 为主键，数据库层直接阻止重复选课；`courses.code`、`users.username` 唯一；`visibility` 只允许 `course/draft/private`，教师资料限定 `course/draft`；`materials.owner_id` 与登录用户一致才允许修改/删除；资料与分块通过 `material_id` 级联维护（应用层事务删除）。数据库层另建 6 个外键：`courses.teacher_id → users.id`、`enrollments.course_id → courses.id`、`enrollments.student_id → users.id`、`materials.course_id → courses.id`、`materials.owner_id → users.id`、`chunks.material_id → materials.id`，插入不存在的课程、用户或资料会被外键直接拒绝（错误码 1452）。

**关系表与向量的分工**：6 张关系表是唯一的数据源，负责用户、课程、选课、资料、分块与问答审计；SeekDB 的 Collection 只是检索索引，保存分块文本与 `material_id/course_id/owner_id/visibility` 元数据。两者通过 `chunks.id`（`m{material_id}-c{序号}`）一一对应，写入、改可见性、删除时在同一业务方法内同步更新，读取时以关系表为准回查课程与上传者信息，因此 Collection 的 metadata 不承担关系模式职责。

### 6.2 业务功能与异常

- 角色登录、个人信息维护；教师建课；学生浏览、选课、退课、查看已选；
- 约束：重复选课、容量不足（CS301 2/2）、未选课上传、非法文件类型、文件超 10MB、越权修改/删除，全部抛出业务异常并被演示脚本捕获；
- 上传失败会回滚 `materials` 行，选课计数始终与 `enrollments` 一致；
- 条件查询与统计：课程关键字查询、按角色限定范围的资料查询、选课人数 / 资料数 / 分块数统计。

### 6.3 权限内检索（本实验重点）

要求“不能先检索其他学生的私人资料、再靠提示词隐藏”，因此检索条件直接写进向量查询的 `where`：

```python
# 教师公开资料：仅本课程、且已选课学生可见
public = collection.query(query_texts=[q], n_results=3,
    where={"course_id": {"$eq": cid}, "visibility": {"$eq": "course"}})

# 学生私人资料：强制 owner_id 等于本人
private = collection.query(query_texts=[q], n_results=3,
    where={"course_id": {"$eq": cid}, "visibility": {"$eq": "private"},
           "owner_id": {"$eq": student_id}})
```

- `draft` 不进入任何学生查询；
- 两次查询结果按距离合并取 Top-K，`blocked_chunks`（被规则挡掉的块数）由 SQL 统计并展示；
- 演示校验：Bob 问同一问题时，候选集中没有 Ann 的私人笔记；Cara 未选课时提问直接报权限错误。

### 6.4 可见性实时同步

资料删除或权限变化后，必须立刻影响检索，而不是等重建索引：

- 教师把 Lecture 08 从 `course` 改为 `draft`：`collection.update` 修改 metadata + `chunks` 表同步，学生下一次提问就查不到；演示中改前命中 `m2-c00/m2-c01`、改后命中列表不再含 m2；
- 学生删除自己的笔记：`collection.delete` + `materials`/`chunks` 行删除，再次提问不再引用；
- 每次问答写 `qa_logs`，记录引用来源（material_id、标题、可见性、距离），可审计是否越权引用。

### 6.5 Web 前端

```powershell
.\start_web.bat
# 或
.\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8765 --app-dir lab2\web
```

打开 <http://127.0.0.1:8765>，演示账号（页面可点击填充）：

| 账号 | 密码 | 角色 |
|---|---|---|
| `s_ann` / `s_bob` / `s_cara` | 同名 | 学生 |
| `t_zhang` / `t_li` | 同名 | 教师 |

四个视图：

- **课程与选课**：卡片列表、容量进度条、选课/退课、教师建课；
- **课程资料**：标题/课程筛选，上传真实文件（pdf/pptx/docx/txt/md，服务端抽取正文并切块入索引），「下载」原始文件，教师发布/转草稿、删除；
- **RAG 问答**：答案 + 引用来源 + “权限过滤拦下 N 个块”标记，右侧问答历史；
- **数据统计**：选课人数/容量、资料总数、分块数、可见性分布。

操作截图（演示材料）保存在 `.screenshots/`：登录页、学生课程与选课、选课二次确认、学生资料、教师资料管理、RAG 问答、数据统计，共 7 张。

接口（`lab2/web/app.py`）：`/api/login`、`/api/logout`、`/api/me`、`/api/profile`、`/api/courses`（GET/POST）、`/api/courses/{id}/enroll|drop`、`/api/my/courses`、`/api/materials`（GET/POST）、`/api/materials/{id}`（PATCH/DELETE）、`/api/materials/{id}/download`、`/api/ask`、`/api/qa-history`、`/api/stats/{id}`、`/api/health`。除首页、静态资源、登录、退出和健康检查外，其余接口都要求 `Authorization: Bearer <token>`；课程、资料、问答、统计还会按角色与选课关系再次校验数据范围。服务启动时重建 `lab2` 库并写入种子数据，嵌入式连接由全局锁串行访问。

下载接口会按角色再校验一次可见性：学生只能下载已选课程的公开资料与自己的私人资料，草稿与他人私人资料返回 400；教师只能下载自己课程的公开资料与草稿。文件字节保存在 `lab2/storage/`，下载时按真实 MIME 类型返回（`application/pdf`、PPTX/DOCX 的 Office 类型、`text/markdown` 等），内容与上传文件逐字节一致。

演示数据不再是“文本假装成 pptx/pdf”：`files.py` 用 python-pptx / reportlab / python-docx 生成真实的 PPTX、PDF、DOCX 文件，入库时用 pypdf / python-docx / python-pptx 抽取正文，RAG 检索与权限逻辑完全基于抽取出的文本。

### 6.6 索引设计

| 索引 | 定义 | 作用 |
|---|---|---|
| `PRIMARY` (enrollments) | `(course_id, student_id)` | 天然阻止重复选课；按课程统计人数走前缀索引 |
| `idx_enrollments_student` | `(student_id)` | “我的课程”、学生维度统计 |
| `uk_users_username` / `uk_courses_code` | 唯一索引 | 登录查询、课程编号唯一性由数据库保证 |
| `idx_materials_course_vis` | `(course_id, visibility)` | 课程资料查询与权限过滤的主要入口 |
| `idx_materials_owner` | `(owner_id)` | 学生/教师维护“我的资料” |
| `idx_chunks_material` | `(material_id)` | 删除或重建资料时按资料定位分块 |
| `idx_chunks_course_vis` | `(course_id, visibility)` | 计算 `blocked_chunks` 与课程分块统计 |
| `idx_qa_logs_student` | `(student_id)` | 问答历史按学生过滤 |
| Collection HNSW | 向量维度 384，cosine | 语义检索近似最近邻，避免全量距离计算 |

索引验证写在 [sql/queries.sql](file:///d:/数据库系统/数智系统综合应用实验/sql/queries.sql) 第 8 组：`show index from materials` 查看定义，`explain select ... where course_id = ? and visibility = ?` 确认走 `idx_materials_course_vis`；向量侧在实验 0 中已用 `explain` 对比 `VECTOR INDEX SCAN` 与全表扫描。

### 6.7 事务与一致性

三个多步骤场景均使用显式事务（`start transaction` / `commit` / `rollback`）：

1. **选课**：`select ... for update` 锁定课程行 → 校验重复与容量 → 插入选课记录 → 事务内重新统计人数。并发选同一门课时后到的事务等待行锁，避免两个请求同时通过容量检查造成超额；任一校验失败整体回滚。
2. **资料上传**：`materials` 行与 `chunks` 行写在同一事务内；文件落盘和向量写入失败时回滚 SQL，并补偿删除已写文件与已生成的向量。
3. **删除/改可见性**：先删除或更新 Collection 中的向量，再用事务同步删除/更新 `chunks` 与 `materials`，保证“检索即时失效”与关系数据一致。

演示脚本会对比失败操作前后的选课记录数（`before -> after`），验证不存在课程、容量不足等失败场景回滚后不留下半成品数据。

```python
with self._tx() as cur:                      # service.py
    cur.execute("select * from courses where id = %s for update", (course_id,))
    ...                                       # 校验重复选课与容量
    cur.execute("insert into enrollments ...")
    cur.execute("select count(*) ...")        # 事务内统计
```

### 6.8 SQL 文件与关键查询

| 文件 | 内容 |
|---|---|
| [schema.sql](file:///d:/数据库系统/数智系统综合应用实验/sql/schema.sql) | 建库、6 张表、6 个外键、唯一约束与 8 个二级索引 |
| [seed.sql](file:///d:/数据库系统/数智系统综合应用实验/sql/seed.sql) | 5 个用户（口令 SHA-256）、3 门课程、3 条选课记录 |
| [queries.sql](file:///d:/数据库系统/数智系统综合应用实验/sql/queries.sql) | 8 组查询：多表 JOIN、聚合统计、条件查询、权限视角、问答审计、索引验证 |

多表 JOIN（课程 + 教师 + 选课人数）：

```sql
select c.id, c.code, c.title, u.display_name as teacher_name, c.capacity,
       count(e.student_id) as enrolled
from courses c
join users u on u.id = c.teacher_id
left join enrollments e on e.course_id = c.id and e.status = 'active'
group by c.id, c.code, c.title, u.display_name, c.capacity;
```

聚合统计（每门课的可见性分布与容量余量）在种子数据上的结果：CS301 公开资料 2、草稿 1、私人 2，选课 2/2 余量 0；CS302 选课 1/30 余量 29；演示脚本再上传一份课件后 CS301 的公开资料变为 3 份。

### 6.9 测试用例与结果

| # | 场景 | 输入 | 期望 | 实际 |
|---|---|---|---|---|
| 1 | 正常选课 | Cara 选 CS303（0/1） | 成功，人数 0→1 | 通过 |
| 2 | 重复选课 | Ann 再选 CS301 | 拒绝“重复选课” | 400 |
| 3 | 容量不足 | Cara 选 CS301（2/2） | 拒绝“容量不足” | 400 |
| 4 | 未选课问答 | Cara 问 CS301 | 拒绝访问 | 400 |
| 5 | 未选课上传 | Cara 上传 CS301 笔记 | 拒绝 | 400 |
| 6 | 非本课教师管理 | Li 上传 CS301 资料 | 拒绝 | 400 |
| 7 | 学生改可见性 | Ann 把私人笔记改 course | 拒绝 | 400 |
| 8 | 删除他人资料 | Ann 删除教师上传的课件 | 拒绝 | 400 |
| 9 | 非法文件类型 | 上传 `virus.exe` | 拒绝并提示类型 | 400 |
| 10 | 文件超限 | 上传 11MB PDF | 拒绝并提示上限 | 400 |
| 11 | 资料转草稿 | 教师把 Lecture 08 改 draft | 学生检索立即不再命中 | 通过 |
| 12 | 删除资料 | Ann 删除自己的笔记 | 检索引用立即消失 | 通过 |
| 13 | 越权检索 | Bob 提问同一问题 | 候选中无 Ann 私人笔记 | blocked 统计验证 |
| 14 | 上传失败回滚 | 索引写入异常 | 资料行、分块、文件均不存在 | 通过 |
| 15 | 数据不存在 | 选不存在的课程 id=999 | 拒绝并回滚 | 400 |
| 16 | 失败回滚一致性 | 对比失败前后选课记录数 | 数量不变，无半成品 | 通过 |
| 17 | 外键约束 | 直接插入 course_id=999 的选课记录 | 数据库拒绝 | 1452 |

完整结果见三份 `*_run.log` 与 [测试用例与结果.md](file:///d:/数据库系统/数智系统综合应用实验/docs/测试用例与结果.md)（正常流程、非法操作、权限控制、异常处理、检索效果五组用例及实测结果），Web 操作截图见 `.screenshots/`；演示脚本把每一项异常都作为断言执行，失败会中断。当前 `lab2` 演示共 18 项校验（业务、权限、事务）全部通过。另有 Web 接口实测 17/17 通过：登录、建课、资料上传、下载（字节一致）、转草稿、改名、删除、未授权与未选课拦截、空问题拦截、问答、统计与历史查询。

### 6.10 验收要求对照

| 要求 | 实现位置 |
|---|---|
| 需求分析、角色与业务流程 | README 6.1 / 6.2，报告“需求分析” |
| ER 图、关系模式、主外键约束 | README 6.1（图 + 模式），`sql/schema.sql` |
| ≥3 张关联业务表 + SQL 建表 | 6 张表，`sql/schema.sql` |
| 增删改查 + JOIN + 聚合 | 服务层 + `sql/queries.sql` 第 1~7 组 |
| 索引设计与说明 | 6.6 索引表，`sql/queries.sql` 第 8 组 |
| 事务与一致性场景 | 6.7 选课 / 上传 / 删除三个场景 |
| 可交互界面与可重复运行 | Web（登录 + 课程与选课 / 课程资料 / RAG 问答 / 数据统计），`start_web.bat`、`run_all.bat` |
| 两类角色权限与服务端校验 | 教师/学生，`service.py` 全部方法先校验再执行 |
| 异常处理与状态正确 | 6.9 的 17 条用例 |
| SeekDB 智能检索关联业务数据 | 6.3 权限检索 + 引用含课程/类型/上传者 |
| 数据变更维护检索 | 6.4 可见性同步与删除同步 |

---

## 七、实验之间的关系

```
lab0  环境 + SQL/Collection CRUD + 向量检索与索引
  └── lab1 用 Collection 做知识库：切块、Embedding、Top-K、阈值、引用生成
        └── lab2 把 RAG 放进业务系统：多课程、多用户、元数据权限过滤、可见性同步、Web 界面
```

---

## 八、LLM 配置

工程根目录 `.env`（已加入 `.gitignore`）。新环境先复制模板再填密钥：

```powershell
Copy-Item .env.example .env
```

```ini
DEEPSEEK_API_KEY=sk-xxxxxxxx
RAG_LLM_BASE_URL=https://api.deepseek.com/v1
RAG_LLM_MODEL=deepseek-chat
```

- 缺少 key 时回退离线模板生成，流程不中断；
- 接口异常同样回退，并在答案中标注原因；
- 换成其他 OpenAI 兼容服务只需改这三项。

---

## 九、常见问题

**1. 报 `seekdb_open failed: code=-1`**

嵌入式引擎只接受 ASCII 数据目录。工程路径含中文时脚本会自动退到 `%TEMP%\seekdb_lab0_data`；也可手动指定：

```powershell
$env:SEEKDB_LAB_DATA = "C:\seekdb_lab0"
```

**2. 中文资料检索效果差**

内置 embedding 是英文模型 `all-MiniLM-L6-v2`，中文相似度排序不可靠。本实验语料统一为英文；中文场景需替换 `embedding_function`（如 bge-m3、text2vec）。

**3. 日志中文乱码**

`run_all.py` 为子进程设置 `PYTHONIOENCODING=utf-8` 并按 UTF-8 写日志；自行重定向输出时请保持同样的编码设置。

**4. bat 中为什么是英文提示**

cmd 对含中文的批处理会因代码页（936/65001）解析错乱，因此 `run_all.bat`、`start_web.bat` 保持纯 ASCII，中文输出由 Python 负责。

**5. Web 页面数据每次启动都重置**

服务启动时执行 `reset_schema` + 种子数据，便于演示与复现；如需保留数据，去掉 `Platform()` 初始化中的重建逻辑即可。
