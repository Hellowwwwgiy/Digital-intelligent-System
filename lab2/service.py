"""实验 2 业务层：用户、课程、选课、资料、统计与 RAG 问答，全部带权限校验。"""

from contextlib import contextmanager
from pathlib import Path

import files
from db import DB_NAME, hash_password, open_client, open_sql, reset_schema, seed
from rag import ChunkIndex, MAX_DISTANCE, TOP_K, generate


class PlatformError(Exception):
    """业务规则或权限校验失败。"""


class Platform:
    def __init__(self, with_seed: bool = True):
        self.client = open_client(DB_NAME)
        self.conn = open_sql(self.client, DB_NAME)  # 先连默认库，reset_schema 内再切到 lab2
        reset_schema(self.conn)
        seed(self.conn)
        self.index = ChunkIndex(self.client, self.conn)
        if with_seed:
            files.clear_storage()
            self._seed_materials()

    # ------------------------------ 内部工具 ------------------------------
    @contextmanager
    def _tx(self):
        """多步骤业务操作的显式事务：中途失败整体回滚，避免半完成状态。"""
        cur = self.conn.cursor()
        try:
            cur.execute("start transaction")
            yield cur
            cur.execute("commit")
        except PlatformError:
            cur.execute("rollback")
            raise
        except Exception as exc:
            cur.execute("rollback")
            raise PlatformError(f"事务执行失败，已回滚：{exc}") from exc
        finally:
            cur.close()

    def _next_id(self, table: str) -> int:
        cur = self.conn.cursor()
        cur.execute(f"select coalesce(max(id), 0) as m from {table}")
        value = cur.fetchone()["m"] + 1
        cur.close()
        return value

    def _user(self, user_id: int) -> dict:
        cur = self.conn.cursor()
        cur.execute("select * from users where id = %s", (user_id,))
        user = cur.fetchone()
        cur.close()
        if not user:
            raise PlatformError(f"用户 {user_id} 不存在")
        return user

    def _course(self, course_id: int) -> dict:
        cur = self.conn.cursor()
        cur.execute("select * from courses where id = %s", (course_id,))
        course = cur.fetchone()
        cur.close()
        if not course:
            raise PlatformError(f"课程 {course_id} 不存在")
        return course

    def _is_enrolled(self, course_id: int, student_id: int) -> bool:
        cur = self.conn.cursor()
        cur.execute(
            "select 1 as ok from enrollments where course_id = %s and student_id = %s and status = 'active'",
            (course_id, student_id),
        )
        row = cur.fetchone()
        cur.close()
        return row is not None

    def _teacher_owns(self, course: dict, user: dict) -> bool:
        return user["role"] == "teacher" and course["teacher_id"] == user["id"]

    def _enrolled_count(self, course_id: int) -> int:
        cur = self.conn.cursor()
        cur.execute(
            "select count(*) as c from enrollments where course_id = %s and status = 'active'", (course_id,)
        )
        count = cur.fetchone()["c"]
        cur.close()
        return count

    def _insert_material(
        self, course_id, owner_id, visibility, title, filename, file_type, data: bytes, content: str
    ) -> dict:
        """落盘真实文件 + 资料行 + 分块行放在同一事务，任一步失败整体回滚。"""
        material_id = self._next_id("materials")
        path = files.save_bytes(material_id, filename, data)
        size_kb = max(1, round(len(data) / 1024))
        material = {
            "id": material_id,
            "course_id": course_id,
            "owner_id": owner_id,
            "visibility": visibility,
            "title": title,
            "file_name": filename,
            "file_path": str(path),
            "file_type": file_type,
            "size_kb": size_kb,
            "content": content,
        }
        try:
            with self._tx() as cur:
                cur.execute(
                    "insert into materials (id, course_id, owner_id, visibility, title, file_name, file_path, "
                    "file_type, size_kb, content) values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (material_id, course_id, owner_id, visibility, title, filename, str(path),
                     file_type, size_kb, content),
                )
                material["chunks"] = self.index.add_material(material)
        except Exception as exc:  # SQL 已回滚，再清理向量与磁盘文件
            self.index.drop_material_vectors(material_id)
            path.unlink(missing_ok=True)
            raise PlatformError(f"资料上传失败，已回滚：{exc}") from exc
        return material

    def _seed_materials(self) -> None:
        for item in files.demo_materials():
            self._insert_material(
                item["course_id"], item["owner_id"], item["visibility"], item["title"],
                item["filename"], item["file_type"], item["data"], item["content"],
            )

    # ------------------------------ 用户 ------------------------------
    def login(self, username: str, password: str) -> dict:
        cur = self.conn.cursor()
        cur.execute("select * from users where username = %s", (username,))
        user = cur.fetchone()
        cur.close()
        if not user or user["password_hash"] != hash_password(username, password):
            raise PlatformError("用户名或密码错误")
        user.pop("password_hash")
        return user

    def update_profile(self, user: dict, display_name: str) -> dict:
        if not display_name.strip():
            raise PlatformError("显示名称不能为空")
        cur = self.conn.cursor()
        cur.execute("update users set display_name = %s where id = %s", (display_name.strip(), user["id"]))
        cur.close()
        updated = self._user(user["id"])
        updated.pop("password_hash")
        return updated

    # ------------------------------ 课程与选课 ------------------------------
    def list_courses(self, keyword: str | None = None) -> list[dict]:
        cur = self.conn.cursor()
        sql = (
            "select c.*, u.display_name as teacher_name, "
            "(select count(*) from enrollments e where e.course_id = c.id and e.status = 'active') as enrolled "
            "from courses c join users u on u.id = c.teacher_id"
        )
        params: tuple = ()
        if keyword:
            sql += " where c.code like %s or c.title like %s"
            params = (f"%{keyword}%", f"%{keyword}%")
        cur.execute(sql + " order by c.id", params)
        rows = cur.fetchall()
        cur.close()
        return rows

    def create_course(self, teacher: dict, code: str, title: str, capacity: int, description: str = "") -> dict:
        if teacher["role"] != "teacher":
            raise PlatformError("只有教师可以创建课程")
        if capacity <= 0:
            raise PlatformError("课程容量必须大于 0")
        course_id = self._next_id("courses")
        cur = self.conn.cursor()
        try:
            cur.execute(
                "insert into courses (id, code, title, teacher_id, capacity, description) values (%s,%s,%s,%s,%s,%s)",
                (course_id, code, title, teacher["id"], capacity, description),
            )
        except Exception as exc:
            raise PlatformError(f"课程编号 {code} 已存在") from exc
        finally:
            cur.close()
        return self._course(course_id)

    def enroll(self, student: dict, course_id: int) -> dict:
        """选课：锁定课程行后重新校验重复与容量，插入与计数在同一事务内完成。"""
        if student["role"] != "student":
            raise PlatformError("只有学生可以选课")
        with self._tx() as cur:
            cur.execute("select * from courses where id = %s for update", (course_id,))
            course = cur.fetchone()
            if not course:
                raise PlatformError(f"课程 {course_id} 不存在")
            cur.execute(
                "select 1 as ok from enrollments where course_id = %s and student_id = %s and status = 'active'",
                (course_id, student["id"]),
            )
            if cur.fetchone():
                raise PlatformError("重复选课：该学生已选过这门课")
            cur.execute(
                "select count(*) as c from enrollments where course_id = %s and status = 'active'", (course_id,)
            )
            enrolled = cur.fetchone()["c"]
            if enrolled >= course["capacity"]:
                raise PlatformError(f"课程容量不足：{course['title']} 上限 {course['capacity']} 人")
            cur.execute(
                "insert into enrollments (course_id, student_id, status) values (%s,%s,'active')",
                (course_id, student["id"]),
            )
        return {"course_id": course_id, "enrolled": enrolled + 1, "capacity": course["capacity"]}

    def drop(self, student: dict, course_id: int) -> dict:
        """退课：删除选课记录后重新统计人数，事务保证记录与统计一致。"""
        with self._tx() as cur:
            cur.execute("select * from courses where id = %s for update", (course_id,))
            if not cur.fetchone():
                raise PlatformError(f"课程 {course_id} 不存在")
            cur.execute(
                "select 1 as ok from enrollments where course_id = %s and student_id = %s and status = 'active'",
                (course_id, student["id"]),
            )
            if not cur.fetchone():
                raise PlatformError("退课失败：该学生没有选这门课")
            cur.execute(
                "delete from enrollments where course_id = %s and student_id = %s", (course_id, student["id"])
            )
            cur.execute(
                "select count(*) as c from enrollments where course_id = %s and status = 'active'", (course_id,)
            )
            enrolled = cur.fetchone()["c"]
        return {"course_id": course_id, "enrolled": enrolled}

    def my_courses(self, student: dict) -> list[dict]:
        cur = self.conn.cursor()
        cur.execute(
            "select c.id, c.code, c.title, u.display_name as teacher_name "
            "from enrollments e join courses c on c.id = e.course_id join users u on u.id = c.teacher_id "
            "where e.student_id = %s and e.status = 'active' order by c.id",
            (student["id"],),
        )
        rows = cur.fetchall()
        cur.close()
        return rows

    # ------------------------------ 资料管理 ------------------------------
    def upload_material(
        self, user: dict, course_id: int, filename: str, data: bytes,
        title: str | None = None, visibility: str | None = None,
    ) -> dict:
        """上传真实文件：校验类型/大小 → 落盘 → 抽文本 → 入库建索引。"""
        course = self._course(course_id)
        file_type = files.file_type_of(filename)
        if file_type not in files.ALLOWED_TYPES:
            raise PlatformError(f"文件类型不合规：{filename}，允许 {sorted(files.ALLOWED_TYPES)}")
        if not data:
            raise PlatformError("文件为空，无法建立索引")
        size_kb = max(1, round(len(data) / 1024))
        if size_kb > files.MAX_SIZE_KB:
            raise PlatformError(f"文件大小不合规：{size_kb}KB，上限 {files.MAX_SIZE_KB}KB")
        try:
            content = files.extract_text(data, file_type)
        except Exception as exc:
            raise PlatformError(f"文件解析失败：{exc}") from exc
        if not content.strip():
            raise PlatformError("文件没有可提取的文字，无法建立索引")

        if user["role"] == "teacher":
            if not self._teacher_owns(course, user):
                raise PlatformError("权限不足：教师只能管理自己负责课程的公共资料")
            final_visibility = visibility or "course"
            if final_visibility not in {"course", "draft"}:
                raise PlatformError("教师资料可见性只能是 course 或 draft")
        else:
            if not self._is_enrolled(course_id, user["id"]):
                raise PlatformError("权限不足：未选课学生不能上传该课程资料")
            final_visibility = "private"

        final_title = (title or Path(filename).stem).strip() or Path(filename).stem
        return self._insert_material(
            course_id, user["id"], final_visibility, final_title, filename, file_type, data, content
        )

    def update_material(self, user: dict, material_id: int, title=None, content=None, visibility=None) -> dict:
        material = self._material(material_id)
        self._require_owner(user, material)
        if visibility is not None:
            if user["role"] != "teacher":
                raise PlatformError("学生不能修改资料可见性")
            if visibility not in {"course", "draft"}:
                raise PlatformError("教师资料可见性只能是 course 或 draft")
        with self._tx() as cur:
            if title:
                cur.execute("update materials set title = %s where id = %s", (title, material_id))
            if visibility:
                cur.execute("update materials set visibility = %s where id = %s", (visibility, material_id))
                cur.execute("update chunks set visibility = %s where material_id = %s", (visibility, material_id))
        if content:
            self.index.delete_material(material_id)
            material["content"] = content
            material["title"] = title or material["title"]
            material["visibility"] = visibility or material["visibility"]
            self.index.add_material(material)
        elif visibility or title:
            self.index.update_metadata(material_id, visibility=visibility or None, title=title or None)
        return self._material(material_id)

    def delete_material(self, user: dict, material_id: int) -> dict:
        """删除资料：先删向量，再用同一事务删除分块与资料行，最后清理磁盘文件。"""
        material = self._material(material_id)
        self._require_owner(user, material)
        self.index.drop_material_vectors(material_id)
        with self._tx() as cur:
            cur.execute("delete from chunks where material_id = %s", (material_id,))
            cur.execute("delete from materials where id = %s", (material_id,))
        if material.get("file_path"):
            Path(material["file_path"]).unlink(missing_ok=True)
        return {"deleted": material_id}

    def material_for_download(self, user: dict, material_id: int) -> dict:
        """下载前按角色复核可见性：未选课、草稿、他人私人资料一律拒绝。"""
        material = self._material(material_id)
        course = self._course(material["course_id"])
        if user["role"] == "teacher":
            if not self._teacher_owns(course, user) or material["visibility"] == "private":
                raise PlatformError("权限不足：不能下载该资料")
        else:
            if not self._is_enrolled(course["id"], user["id"]):
                raise PlatformError("权限不足：未选课学生不能下载该课程资料")
            if material["visibility"] == "draft":
                raise PlatformError("权限不足：草稿资料不对学生开放")
            if material["visibility"] == "private" and material["owner_id"] != user["id"]:
                raise PlatformError("权限不足：不能下载其他同学的私人资料")
        return material

    def _material(self, material_id: int) -> dict:
        cur = self.conn.cursor()
        cur.execute("select * from materials where id = %s", (material_id,))
        material = cur.fetchone()
        cur.close()
        if not material:
            raise PlatformError(f"资料 {material_id} 不存在")
        return material

    def _require_owner(self, user: dict, material: dict) -> None:
        if material["owner_id"] != user["id"]:
            raise PlatformError("权限不足：只能修改或删除自己上传的资料")
        if material["visibility"] == "private" and user["role"] != "student":
            raise PlatformError("私人资料只能由学生本人维护")

    def search_materials(self, user: dict, keyword: str | None = None, course_id: int | None = None) -> list[dict]:
        """按角色限定范围的条件查询。"""
        cur = self.conn.cursor()
        sql = (
            "select m.id, m.course_id, c.code as course_code, m.title, m.file_type, m.size_kb, "
            "m.visibility, m.owner_id, u.display_name as owner "
            "from materials m join users u on u.id = m.owner_id join courses c on c.id = m.course_id "
            "where 1 = 1"
        )
        params: list = []
        if user["role"] == "student":
            sql += (
                " and ((m.course_id in (select course_id from enrollments where student_id = %s and status = 'active')"
                " and m.visibility = 'course') or (m.owner_id = %s and m.visibility = 'private'))"
            )
            params += [user["id"], user["id"]]
        else:
            sql += (
                " and m.course_id in (select id from courses where teacher_id = %s)"
                " and m.visibility in ('course', 'draft')"
            )
            params.append(user["id"])
        if course_id:
            sql += " and m.course_id = %s"
            params.append(course_id)
        if keyword:
            sql += " and m.title like %s"
            params.append(f"%{keyword}%")
        cur.execute(sql + " order by m.course_id, m.id", params)
        rows = cur.fetchall()
        cur.close()
        return rows

    def stats(self, user: dict, course_id: int) -> dict:
        course = self._course(course_id)
        if user["role"] == "teacher":
            if not self._teacher_owns(course, user):
                raise PlatformError("权限不足：教师只能查看自己负责课程的统计")
        elif not self._is_enrolled(course_id, user["id"]):
            raise PlatformError("权限不足：未选课学生不能查看该课程统计")
        cur = self.conn.cursor()
        cur.execute(
            "select visibility, count(*) as c from materials where course_id = %s group by visibility", (course_id,)
        )
        by_visibility = {row["visibility"]: row["c"] for row in cur.fetchall()}
        cur.execute("select count(*) as c from chunks where course_id = %s", (course_id,))
        chunk_count = cur.fetchone()["c"]
        cur.close()
        return {
            "course": f"{course['code']} {course['title']}",
            "enrolled": self._enrolled_count(course_id),
            "capacity": course["capacity"],
            "materials": sum(by_visibility.values()),
            "by_visibility": by_visibility,
            "chunks": chunk_count,
        }

    # ------------------------------ RAG 问答 ------------------------------
    def _enrich_hits(self, hits: list[dict]) -> list[dict]:
        """给检索命中补充课程编号、文件类型、上传者等结构化业务信息。"""
        ids = sorted({hit["material_id"] for hit in hits})
        if not ids:
            return hits
        marks = ",".join(["%s"] * len(ids))
        cur = self.conn.cursor()
        cur.execute(
            "select m.id, m.file_type, c.code as course_code, c.title as course_title, "
            "u.display_name as owner_name from materials m "
            "join courses c on c.id = m.course_id join users u on u.id = m.owner_id "
            f"where m.id in ({marks})",
            ids,
        )
        mapping = {row["id"]: row for row in cur.fetchall()}
        cur.close()
        for hit in hits:
            meta = mapping.get(hit["material_id"], {})
            hit["course_code"] = meta.get("course_code")
            hit["course_title"] = meta.get("course_title")
            hit["file_type"] = meta.get("file_type")
            hit["owner_name"] = meta.get("owner_name")
        return hits

    def ask(self, student: dict, course_id: int, question: str) -> dict:
        if student["role"] != "student":
            raise PlatformError("只有学生可以发起课程问答")
        if not self._is_enrolled(course_id, student["id"]):
            raise PlatformError("权限不足：未选课学生不能访问该课程的问答")
        if not question.strip():
            raise PlatformError("问题不能为空")

        hits, blocked = self.index.search(course_id, student["id"], question, k=TOP_K)
        hits = self._enrich_hits(hits)
        kept = [hit for hit in hits if hit["distance"] <= MAX_DISTANCE]
        if not kept:
            answer, backend = "The knowledge base does not cover this question.", "retrieval-miss"
        else:
            answer, backend = generate(question, kept)
        self._log_qa(course_id, student["id"], question, answer, hits, backend)
        return {
            "answer": answer,
            "backend": backend,
            "hits": hits,
            "used": kept,
            "blocked_chunks": blocked,
        }

    def qa_history(self, student: dict) -> list[dict]:
        """学生的问答记录（含引用来源），用于审计检索范围是否越权。"""
        cur = self.conn.cursor()
        cur.execute(
            "select id, course_id, question, backend, citations from qa_logs "
            "where student_id = %s order by id desc",
            (student["id"],),
        )
        rows = cur.fetchall()
        cur.close()
        return rows

    def _log_qa(self, course_id, student_id, question, answer, hits, backend) -> None:
        import json

        citations = [
            {"material_id": hit["material_id"], "title": hit["title"],
             "course_code": hit.get("course_code"), "file_type": hit.get("file_type"),
             "owner_name": hit.get("owner_name"), "visibility": hit["visibility"],
             "distance": round(hit["distance"], 4)}
            for hit in hits
        ]
        cur = self.conn.cursor()
        cur.execute(
            "insert into qa_logs (id, course_id, student_id, question, answer, citations, backend) "
            "values (%s,%s,%s,%s,%s,%s,%s)",
            (self._next_id("qa_logs"), course_id, student_id, question, answer,
             json.dumps(citations, ensure_ascii=False), backend),
        )
        cur.close()

    def close(self) -> None:
        self.client.close()
