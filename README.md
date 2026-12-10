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
create table demo_vec (id int primary key, name varchar(64), embedding vector(4));
insert into demo_vec values (1, 'a', '[0.1, 0.2, 0.3, 0.4]');
select id, name, cosine_distance(embedding, '[0.1,0.2,0.3,0.4]') as d from demo_vec;
```

关键点：**向量就是普通列**，可以与业务字段混存、一起被 `where` 过滤，这是后面权限过滤能下沉到数据库的前提。

### 4.2 `02_crud.py`：两条路径的增删改查

- **SQL 路径**：在 `products` 表上演示 `insert`、`where` 条件查询、`group by` 聚合、`update`（影响行数）、`delete`；
- **Collection 路径**：用 SDK 演示 `add`（自动 embedding）→ `get` → `update` → `upsert` → `delete`，以及 `where={"topic": {"$eq": "数据库"}}` 的元数据过滤。

实验 0 中 Collection 记录数变化：add 3 条 → upsert 后 4 条 → delete 后 3 条；SQL 表插入 5 行，更新 1 行，删除后剩 4 行。两条路径操作的是同一个引擎，可在同一脚本里混用。

### 4.3 `03_vector_search.py`：语义检索与执行计划

1. 15 条英文语料入库，问 “How to build a knowledge base QA system with vector search”，Top-3 命中 k2（0.5145）、k1（0.4623）、k4（0.3834）；
2. 同一语料对比 `cosine` 与 `l2`：cosine 距离 0.4855、l2 距离 6.2049，排序不完全一致，说明度量选择会影响结果；
3. 元数据过滤、批量查询、阈值截断；
4. **SQL 层向量检索**：建 HNSW 向量索引后，`order by cosine_distance(embedding, ?) approximate` 的执行计划为 `VECTOR INDEX SCAN`；去掉索引或 `approximate` 则是全表暴力扫描。

结论：向量索引换的是“快而近似”，不是“精确但慢”，工程上要根据召回要求选择是否走 ANN。

### 4.4 实验中遇到的环境问题

- 嵌入式引擎**只接受 ASCII 数据目录**：工程路径含中文时报 `seekdb_open failed: code=-1`。脚本自动把数据目录退到 `%TEMP%\seekdb_lab0_data`，可用 `SEEKDB_LAB_DATA` 覆盖。
- 默认 embedding 是**英文模型**，中文语料相似度排序不可靠，因此实验语料统一用英文。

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
- 无关问题 “pasta carbonara” 最近距离 0.8618 > 0.75，直接拒答，不调用大模型——**阈值是防止幻觉的第一道闸**；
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

接口（`lab2/web/app.py`）：`/api/login`、`/api/me`、`/api/courses`、`/api/courses/{id}/enroll|drop`、`/api/materials`、`/api/materials/{id}/download`、`/api/ask`、`/api/qa-history`、`/api/stats/{id}`。服务启动时重建 `lab2` 库并写入种子数据，嵌入式连接由全局锁串行访问。

下载接口会按角色再校验一次可见性：学生只能下载已选课程的公开资料与自己的私人资料，草稿与他人私人资料返回 400；教师只能下载自己课程的公开资料与草稿。文件字节保存在 `lab2/storage/`，下载时按真实 MIME 类型返回（`application/pdf`、PPTX/DOCX 的 Office 类型、`text/markdown` 等），内容与上传文件逐字节一致。

演示数据不再是“文本假装成 pptx/pdf”：`files.py` 用 python-pptx / reportlab / python-docx 生成真实的 PPTX、PDF、DOCX 文件，入库时用 pypdf / python-docx / python-pptx 抽取正文，RAG 检索与权限逻辑完全基于抽取出的文本。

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
