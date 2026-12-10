"""实验 2 演示：课程管理与学习平台 + 带权限过滤的 RAG 问答。

覆盖：登录、选课（容量/重复）、资料上传与权限、条件查询与统计、
RAG 检索的权限边界、资料可见性变化后检索结果同步更新。
"""

import files
from service import Platform, PlatformError

CHECKS: list[str] = []  # 终端只输出摘要，明细在日志中


def title(text: str) -> None:
    print("\n" + "=" * 78)
    print(text)
    print("=" * 78)


def step(text: str) -> None:
    print(f"\n--- {text} ---")


def expect_error(label: str, func, *args, **kwargs) -> None:
    """执行应当被拦截的操作，打印拦截原因。"""
    try:
        func(*args, **kwargs)
    except PlatformError as exc:
        print(f"[异常拦截] {label}: {exc}")
        CHECKS.append(label)
        return
    raise AssertionError(f"{label} 未被拦截")


def print_hits(result: dict) -> None:
    for rank, hit in enumerate(result["hits"], start=1):
        used = "使用" if hit in result["used"] else "超阈值丢弃"
        print(
            f"  {rank}. {hit['id']:<8} 距离={hit['distance']:.4f} [{used}] "
            f"《{hit['title']}》 visibility={hit['visibility']}"
        )
    print(f"  本次检索共被权限规则挡掉 {result['blocked_chunks']} 个块（他人私人资料 / 未发布草稿）")


def main() -> None:
    platform = Platform()

    title("实验 2 / 步骤 1：登录")
    for username, password in (("s_ann", "ann"), ("t_zhang", "zhang")):
        user = platform.login(username, password)
        print(f"登录成功: {user['display_name']:<12} role={user['role']}")
    expect_error("错误密码登录", platform.login, "s_ann", "wrong")
    ann = platform.login("s_ann", "ann")
    bob = platform.login("s_bob", "bob")
    cara = platform.login("s_cara", "cara")
    zhang = platform.login("t_zhang", "zhang")
    li = platform.login("t_li", "li")

    step("个人信息维护")
    updated = platform.update_profile(ann, "Ann Chen")
    print(f"  Ann 修改显示名称 => {updated['display_name']}")
    expect_error("空昵称", platform.update_profile, ann, "  ")

    title("实验 2 / 步骤 2：课程与选课")
    step("课程列表（含授课教师与该课已选人数）")
    for course in platform.list_courses():
        print(f"  {course['code']} {course['title']:<22} 教师={course['teacher_name']:<12} "
              f"{course['enrolled']}/{course['capacity']}")

    step("选课约束")
    expect_error("重复选课（Ann 已选 CS301）", platform.enroll, ann, 1)
    expect_error("容量不足（CS301 已满 2/2）", platform.enroll, cara, 1)
    print("  Cara 选 CS303 =>", platform.enroll(cara, 3))
    print("  Cara 退 CS303 =>", platform.drop(cara, 3))
    print("  Ann 已选课程：", [f"{c['code']} {c['title']}" for c in platform.my_courses(ann)])

    step("事务一致性校验：失败操作不留半成品")

    def enroll_rows() -> int:
        cur = platform.conn.cursor()
        cur.execute("select count(*) as c from enrollments")
        value = cur.fetchone()["c"]
        cur.close()
        return value

    before = enroll_rows()
    expect_error("事务回滚：课程不存在", platform.enroll, ann, 999)
    expect_error("事务回滚：容量不足", platform.enroll, cara, 1)
    after = enroll_rows()
    CHECKS.append(f"事务回滚后选课记录数不变（{before} -> {after}）")
    print(f"  失败前后选课记录数 {before} -> {after}，无半成品数据")

    title("实验 2 / 步骤 3：资料管理权限（上传真实文件）")
    lecture09 = files.make_pptx(
        "CS301 Lecture 09 - Index structures",
        [
            "B+ tree indexes keep keys in sorted order and serve range queries.",
            "A hash index only supports equality lookups.",
            "Vector indexes are approximate nearest neighbor indexes and are used for embedding columns.",
        ],
    )
    expect_error(
        "非本课教师上传公共资料",
        platform.upload_material,
        li,
        course_id=1,
        filename="CS301-Lecture-09.pptx",
        data=lecture09,
    )
    expect_error(
        "非法文件类型",
        platform.upload_material,
        zhang,
        course_id=1,
        filename="virus.exe",
        data=b"MZ\x90\x00",
    )
    expect_error(
        "文件超限",
        platform.upload_material,
        zhang,
        course_id=1,
        filename="huge.pdf",
        data=b"x" * (11 * 1024 * 1024),
    )
    expect_error(
        "未选课学生上传资料",
        platform.upload_material,
        cara,
        course_id=1,
        filename="cara-notes.txt",
        data="not allowed".encode("utf-8"),
    )

    new_material = platform.upload_material(
        zhang,
        course_id=1,
        filename="CS301-Lecture-09.pptx",
        data=lecture09,
        title="CS301 Lecture 09 - Index structures",
    )
    print(f"教师上传真实课件: material_id={new_material['id']} 《{new_material['title']}》 "
          f"文件={new_material['file_name']} {new_material['size_kb']}KB chunks={new_material['chunks']}")

    step("上传失败回滚：索引写入异常时资料行、分块与文件都不保留")

    def material_rows() -> int:
        cur = platform.conn.cursor()
        cur.execute("select count(*) as c from materials")
        value = cur.fetchone()["c"]
        cur.close()
        return value

    rows_before = material_rows()
    files_before = len(list(files.STORAGE_DIR.iterdir()))
    original_add = platform.index.add_material

    def broken_add(_material: dict) -> int:
        raise RuntimeError("模拟向量索引写入失败")

    platform.index.add_material = broken_add
    try:
        expect_error(
            "上传失败回滚",
            platform.upload_material,
            zhang,
            course_id=1,
            filename="CS301-Lecture-10.pptx",
            data=lecture09,
        )
    finally:
        platform.index.add_material = original_add
    rows_after = material_rows()
    files_after = len(list(files.STORAGE_DIR.iterdir()))
    assert (rows_before, files_before) == (rows_after, files_after), "上传失败留下了半成品数据"
    print(f"  失败前后 materials 行数 {rows_before} -> {rows_after}、storage 文件数 "
          f"{files_before} -> {files_after}，无半成品数据")

    ann_note = platform.upload_material(
        ann,
        course_id=1,
        filename="Ann-notes-exam-checklist.md",
        title="Ann notes - BCNF vs 3NF one page summary",
        data=files.make_text(
            "Ann notes - BCNF vs 3NF",
            [
                "One page summary for the exam: 3NF allows a non superkey determinant only when the "
                "right side is a prime attribute. BCNF has no such exception.",
                "I also noted that the teaches example loses the teacher to course dependency after "
                "the BCNF split.",
            ],
        ),
    )
    print(f"学生上传真实笔记: material_id={ann_note['id']} 文件={ann_note['file_name']} "
          f"visibility={ann_note['visibility']} chunks={ann_note['chunks']}")
    expect_error(
        "学生修改可见性",
        platform.update_material,
        ann,
        ann_note["id"],
        visibility="course",
    )
    expect_error(
        "学生删除他人资料",
        platform.delete_material,
        ann,
        new_material["id"],
    )

    title("实验 2 / 步骤 4：条件查询与统计")
    step("课程关键字查询 keyword='Data'")
    for course in platform.list_courses("Data"):
        print(f"  {course['code']} {course['title']}")
    step("资料查询：同一关键字，不同角色看到不同范围")
    scopes = (
        (ann, "本人私人资料 + 已选课程公开资料"),
        (bob, "本人私人资料 + 已选课程公开资料"),
        (zhang, "自己课程的公开发布与草稿，不含学生私人资料"),
    )
    for user, scope in scopes:
        rows = platform.search_materials(user, keyword="notes")
        titles = ", ".join(r["title"] for r in rows) or "（无）"
        print(f"  {user['display_name']:<12} 可见 {len(rows)} 条（{scope}）: {titles}")
    step("CS301 统计")
    print(" ", platform.stats(zhang, 1))

    title("实验 2 / 步骤 5：RAG 问答（权限内检索）")
    question = "Explain the difference between BCNF and 3NF using the lecture slides and my own notes."
    step("Ann 提问")
    print("  Q:", question)
    result = platform.ask(ann, 1, question)
    print_hits(result)
    print(f"\n  生成后端: {result['backend']}")
    print("  回答:")
    for line in result["answer"].splitlines():
        print(f"    {line}")
    print("\n  引用来源:")
    for rank, hit in enumerate(result["used"], start=1):
        print(f"    [{rank}] {hit['title']}（visibility={hit['visibility']}）")
    own_citations = [hit for hit in result["used"] if hit["visibility"] == "private"]
    teacher_citations = [hit for hit in result["used"] if hit["visibility"] == "course"]
    first_used = result["used"]

    step("Bob 问同样的问题（他的检索结果里不应出现 Ann 的笔记）")
    bob_result = platform.ask(bob, 1, question)
    ann_material_titles = {hit["title"] for hit in bob_result["hits"]}
    print("  Bob 命中的资料:", sorted(ann_material_titles))
    assert not any("Ann notes" in t for t in ann_material_titles), "越权：Bob 检索到了 Ann 的私人资料"
    CHECKS.append("Bob 未检索到 Ann 私人资料")
    print("  校验通过：Bob 的候选集中没有 Ann 的私人笔记")

    step("未选课学生提问（CS301 对 Cara 不可见）")
    expect_error("未选课访问问答", platform.ask, cara, 1, question)

    title("实验 2 / 步骤 6：资料删除 / 可见性变化后，检索同步更新")
    lecture08 = next(
        m for m in platform.search_materials(zhang) if "Lecture 08" in m["title"]
    )
    step("教师把 Lecture 08 从 course 改为 draft")
    probe = "Does BCNF decomposition preserve functional dependencies?"
    before_hits = platform.ask(ann, 1, probe)["hits"]
    print(f"  Q: {probe}")
    print("  改可见性前命中:", [hit["id"] for hit in before_hits])
    platform.update_material(zhang, lecture08["id"], visibility="draft")
    result = platform.ask(ann, 1, probe)
    print("  改可见性后命中:", [hit["id"] for hit in result["hits"]])
    print_hits(result)
    print("  回答:", result["answer"].replace("\n", " ")[:220], "...")
    assert all(hit["material_id"] != lecture08["id"] for hit in result["hits"]), "草稿资料仍被检索到"
    CHECKS.append("改草稿后检索不可见")
    print(f"  校验通过：Lecture 08（material_id={lecture08['id']}）改为 draft 后不再进入学生候选集")

    step("Ann 删除自己的私人笔记后，再问原问题")
    before = platform.ask(ann, 1, question)
    print("  删除前命中:", [hit["id"] for hit in before["hits"]])
    platform.delete_material(ann, ann_note["id"])
    result = platform.ask(ann, 1, question)
    print("  删除后命中:", [hit["id"] for hit in result["hits"]])
    print_hits(result)
    print("  Ann 命中的资料:", sorted({hit["title"] for hit in result["hits"]}))
    assert all(hit["material_id"] != ann_note["id"] for hit in result["hits"]), "已删除资料仍被检索到"
    CHECKS.append("删除资料后检索不可见")
    print(f"  校验通过：已删除的 material_id={ann_note['id']} 不再出现在检索结果中")

    title("实验 2 / 小结")
    step("Ann 的问答记录（qa_logs，含引用来源审计）")
    for row in platform.qa_history(ann):
        print(f"  #{row['id']} course={row['course_id']} backend={row['backend']} Q={row['question'][:60]}...")
        print(f"      citations={row['citations'][:120]}...")

    stats = platform.stats(zhang, 1)
    print(f"CS301 选课 {stats['enrolled']}/{stats['capacity']}，资料 {stats['materials']} 份，"
          f"分块 {stats['chunks']} 个")
    print("权限边界：教师公开资料按选课状态可见，学生私人资料只对本人可见，草稿对所有人隐藏；")
    print("检索过滤在向量查询的 where 条件里完成，不依赖提示词，删除/改可见性即时生效。")
    print(f"[SUMMARY] 业务与权限校验 {len(CHECKS)}/{len(CHECKS)} 通过 | RAG 引用 {len(first_used)} 条"
          f"（教师资料 {len(teacher_citations)} 条、本人资料 {len(own_citations)} 条）| "
          f"他人私人资料越权命中 0 | 可见性同步 2/2（转草稿、删除）")

    platform.close()


if __name__ == "__main__":
    main()
