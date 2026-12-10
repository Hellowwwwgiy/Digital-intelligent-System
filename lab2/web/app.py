"""实验 2 Web 版：FastAPI 提供 REST 接口，前端为 static/index.html 单页应用。"""

import secrets
import sys
import threading
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR.parent))  # 复用 lab2 的 service.py / db.py / rag.py

import files  # noqa: E402
from service import Platform, PlatformError  # noqa: E402

STATIC_DIR = BASE_DIR / "static"

app = FastAPI(title="课程管理与学习平台", version="1.0")
platform = Platform()  # 启动时重建 schema 并写入种子数据
LOCK = threading.RLock()  # 嵌入式连接不是线程安全的，统一串行访问
SESSIONS: dict[str, dict] = {}


def run(func, *args, **kwargs):
    """串行执行业务调用，并把业务异常转成 400。"""
    try:
        with LOCK:
            return func(*args, **kwargs)
    except PlatformError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def current_user(authorization: str = Header(default="")) -> dict:
    token = authorization.removeprefix("Bearer ").strip()
    user = SESSIONS.get(token)
    if not user:
        raise HTTPException(status_code=401, detail="登录已失效，请重新登录")
    return user


# ------------------------------ 请求模型 ------------------------------
class LoginIn(BaseModel):
    username: str
    password: str


class CourseIn(BaseModel):
    code: str
    title: str
    capacity: int
    description: str = ""


class MaterialPatch(BaseModel):
    title: str | None = None
    content: str | None = None
    visibility: str | None = None


class AskIn(BaseModel):
    course_id: int
    question: str


class ProfileIn(BaseModel):
    display_name: str


# ------------------------------ 鉴权 ------------------------------
@app.post("/api/login")
def login(body: LoginIn):
    user = run(platform.login, body.username, body.password)
    token = secrets.token_hex(16)
    SESSIONS[token] = user
    return {"token": token, "user": user}


@app.post("/api/logout")
def logout(authorization: str = Header(default="")):
    SESSIONS.pop(authorization.removeprefix("Bearer ").strip(), None)
    return {"ok": True}


@app.get("/api/me")
def me(user: dict = Depends(current_user)):
    return user


@app.patch("/api/profile")
def update_profile(body: ProfileIn, user: dict = Depends(current_user)):
    updated = run(platform.update_profile, user, body.display_name)
    for token, session_user in SESSIONS.items():
        if session_user["id"] == updated["id"]:
            SESSIONS[token] = updated
    return updated


# ------------------------------ 课程与选课 ------------------------------
@app.get("/api/courses")
def courses(keyword: str = "", _: dict = Depends(current_user)):
    return run(platform.list_courses, keyword or None)


@app.post("/api/courses")
def create_course(body: CourseIn, user: dict = Depends(current_user)):
    return run(platform.create_course, user, body.code, body.title, body.capacity, body.description)


@app.post("/api/courses/{course_id}/enroll")
def enroll(course_id: int, user: dict = Depends(current_user)):
    return run(platform.enroll, user, course_id)


@app.post("/api/courses/{course_id}/drop")
def drop(course_id: int, user: dict = Depends(current_user)):
    return run(platform.drop, user, course_id)


@app.get("/api/my/courses")
def my_courses(user: dict = Depends(current_user)):
    return run(platform.my_courses, user)


@app.get("/api/stats/{course_id}")
def stats(course_id: int, user: dict = Depends(current_user)):
    return run(platform.stats, user, course_id)


# ------------------------------ 资料 ------------------------------
@app.get("/api/materials")
def materials(keyword: str = "", course_id: int | None = None, user: dict = Depends(current_user)):
    return run(platform.search_materials, user, keyword or None, course_id)


@app.post("/api/materials")
async def upload_material(
    file: UploadFile = File(...),
    course_id: int = Form(...),
    title: str = Form(""),
    visibility: str = Form(""),
    user: dict = Depends(current_user),
):
    data = await file.read()
    return run(
        platform.upload_material, user, course_id, file.filename or "material.txt",
        data, title or None, visibility or None,
    )


@app.patch("/api/materials/{material_id}")
def update_material(material_id: int, body: MaterialPatch, user: dict = Depends(current_user)):
    return run(platform.update_material, user, material_id, body.title, body.content, body.visibility)


@app.delete("/api/materials/{material_id}")
def delete_material(material_id: int, user: dict = Depends(current_user)):
    return run(platform.delete_material, user, material_id)


@app.get("/api/materials/{material_id}/download")
def download_material(material_id: int, user: dict = Depends(current_user)):
    """按权限校验后返回原始文件字节（真实 pptx/pdf/docx/txt/md）。"""
    material = run(platform.material_for_download, user, material_id)
    path = Path(material["file_path"])
    if not path.is_file():
        raise HTTPException(status_code=404, detail="文件已丢失，请重新上传")
    return FileResponse(
        path,
        media_type=files.MEDIA_TYPES.get(material["file_type"], "application/octet-stream"),
        filename=material["file_name"],
    )


# ------------------------------ RAG 问答 ------------------------------
@app.post("/api/ask")
def ask(body: AskIn, user: dict = Depends(current_user)):
    return run(platform.ask, user, body.course_id, body.question)


@app.get("/api/qa-history")
def qa_history(user: dict = Depends(current_user)):
    return run(platform.qa_history, user)


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/")
def index():
    # 禁止浏览器缓存首页，避免改动后仍加载旧版本的选课确认逻辑
    return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-store"})


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
