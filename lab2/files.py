"""实验 2 文件层：真实课件/笔记文件的生成、落盘与文本抽取。

演示数据不再是“假装成 pptx/pdf 的纯文本”，而是先生成真正的二进制文件，
入库时抽取正文用于切块与向量检索，下载时原样返回文件字节。
"""

import io
import re
from pathlib import Path
from xml.sax.saxutils import escape

from docx import Document
from pptx import Presentation
from pptx.util import Pt
from pypdf import PdfReader
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

BASE_DIR = Path(__file__).resolve().parent
STORAGE_DIR = BASE_DIR / "storage"

ALLOWED_TYPES = {"pdf", "pptx", "docx", "txt", "md"}
MAX_SIZE_KB = 10 * 1024
MEDIA_TYPES = {
    "pdf": "application/pdf",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "txt": "text/plain; charset=utf-8",
    "md": "text/markdown; charset=utf-8",
}


def file_type_of(filename: str) -> str:
    suffix = Path(filename).suffix.lower().lstrip(".")
    return "md" if suffix == "markdown" else suffix


def safe_filename(filename: str) -> str:
    return re.sub(r'[\\/:*?"<>|]', "_", Path(filename).name) or "material"


def save_bytes(material_id: int, filename: str, data: bytes) -> Path:
    STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    path = STORAGE_DIR / f"{material_id:03d}_{safe_filename(filename)}"
    path.write_bytes(data)
    return path


def clear_storage() -> None:
    """重建演示数据前清空历史文件，避免遗留孤儿文件。"""
    if not STORAGE_DIR.exists():
        return
    for item in STORAGE_DIR.iterdir():
        if item.is_file():
            item.unlink()


# ------------------------------ 文本抽取 ------------------------------
def extract_text(data: bytes, file_type: str) -> str:
    """从文件字节中抽取纯文本，用于切块与向量检索。"""
    if file_type in {"txt", "md"}:
        return data.decode("utf-8", errors="ignore")

    if file_type == "pdf":
        reader = PdfReader(io.BytesIO(data))
        return "\n\n".join((page.extract_text() or "").strip() for page in reader.pages).strip()

    if file_type == "docx":
        document = Document(io.BytesIO(data))
        parts = [p.text.strip() for p in document.paragraphs if p.text.strip()]
        for table in document.tables:
            for row in table.rows:
                cells = [cell.text.strip() for cell in row.cells]
                if any(cells):
                    parts.append(" | ".join(cells))
        return "\n\n".join(parts).strip()

    if file_type == "pptx":
        presentation = Presentation(io.BytesIO(data))
        slides = []
        for slide in presentation.slides:
            lines = []
            for shape in slide.shapes:
                if shape.has_text_frame:
                    for paragraph in shape.text_frame.paragraphs:
                        text = "".join(run.text for run in paragraph.runs).strip()
                        if text:
                            lines.append(text)
            if lines:
                slides.append("\n".join(lines))
        return "\n\n".join(slides).strip()

    raise ValueError(f"不支持的文件类型：{file_type}")


# ------------------------------ 文件生成 ------------------------------
def make_pdf(title: str, paragraphs: list[str]) -> bytes:
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, title=title, leftMargin=56, rightMargin=56)
    styles = getSampleStyleSheet()
    story = [Paragraph(escape(title), styles["Title"]), Spacer(1, 16)]
    for text in paragraphs:
        story.append(Paragraph(escape(text), styles["BodyText"]))
        story.append(Spacer(1, 10))
    doc.build(story)
    return buffer.getvalue()


def make_pptx(title: str, paragraphs: list[str]) -> bytes:
    presentation = Presentation()
    cover = presentation.slides.add_slide(presentation.slide_layouts[0])
    cover.shapes.title.text = title
    cover.placeholders[1].text = "Course platform demo material"
    for text in paragraphs:
        slide = presentation.slides.add_slide(presentation.slide_layouts[1])
        slide.shapes.title.text = text.split(".")[0][:60]
        body = slide.placeholders[1].text_frame
        body.text = text
        body.paragraphs[0].font.size = Pt(14)
    buffer = io.BytesIO()
    presentation.save(buffer)
    return buffer.getvalue()


def make_docx(title: str, paragraphs: list[str]) -> bytes:
    document = Document()
    document.add_heading(title, level=1)
    for text in paragraphs:
        document.add_paragraph(text)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def make_text(title: str, paragraphs: list[str]) -> bytes:
    body = "\n\n".join(paragraphs)
    return f"{title}\n\n{body}\n".encode("utf-8")


# ------------------------------ 演示数据 ------------------------------
DEMO_MATERIALS = [
    {
        "course_id": 1,
        "owner_id": 1,
        "visibility": "course",
        "title": "CS301 Lecture 07 - 3NF and BCNF",
        "filename": "CS301-Lecture-07-3NF-and-BCNF.pptx",
        "file_type": "pptx",
        "paragraphs": [
            "Normal forms classify relations by the functional dependencies they allow.",
            "A relation is in third normal form (3NF) if for every nontrivial functional dependency "
            "X -> A, either X is a superkey, or A is a prime attribute. 3NF therefore tolerates a "
            "dependency whose right hand side is part of some candidate key.",
            "Boyce-Codd normal form (BCNF) is stricter: for every nontrivial functional dependency "
            "X -> A, X must be a superkey. The prime attribute exception of 3NF is removed, so every "
            "relation in BCNF is also in 3NF, but not the other way round.",
            "Example used in class: teaches(student, course, teacher) with teacher -> course. The "
            "dependency teacher -> course violates BCNF because teacher is not a superkey, so the "
            "relation is split into (teacher, course) and (student, teacher).",
        ],
    },
    {
        "course_id": 1,
        "owner_id": 1,
        "visibility": "course",
        "title": "CS301 Lecture 08 - Decomposition trade-offs",
        "filename": "CS301-Lecture-08-Decomposition.pdf",
        "file_type": "pdf",
        "paragraphs": [
            "A decomposition should be lossless and should preserve dependencies.",
            "BCNF decomposition is always lossless but may lose dependency preservation: a dependency "
            "such as teacher -> course can span two relations after the split and can no longer be "
            "checked on a single table.",
            "3NF synthesis always produces a lossless and dependency preserving decomposition, which is "
            "why textbooks first synthesize 3NF and then check BCNF only when dependency preservation is "
            "not required.",
        ],
    },
    {
        "course_id": 1,
        "owner_id": 1,
        "visibility": "draft",
        "title": "CS301 Midterm draft (not published)",
        "filename": "CS301-Midterm-Draft.docx",
        "file_type": "docx",
        "paragraphs": [
            "Draft exam questions about BCNF, 3NF and candidate keys.",
            "This file is still being edited and must not be shown to students.",
        ],
    },
    {
        "course_id": 2,
        "owner_id": 2,
        "visibility": "course",
        "title": "CS302 Lecture 03 - Vector search and RAG",
        "filename": "CS302-Lecture-03-Vector-Search-RAG.pdf",
        "file_type": "pdf",
        "paragraphs": [
            "An embedding maps a chunk of text into a dense vector, and vector search returns the "
            "chunks whose vectors are closest to the question vector.",
            "Retrieval augmented generation adds two steps before generation: chunking the documents "
            "with an overlap, and retrieving the top-k chunks that are visible to the current user. "
            "Generation then answers only from those chunks and cites them by number.",
            "Permission filtering must happen inside the retrieval query, never in the prompt, because "
            "a prompt cannot unsee a chunk that was already retrieved.",
        ],
    },
    {
        "course_id": 1,
        "owner_id": 3,
        "visibility": "private",
        "title": "Ann notes - my 3NF vs BCNF summary",
        "filename": "Ann-notes-3NF-vs-BCNF.md",
        "file_type": "md",
        "paragraphs": [
            "My own summary from the lecture: 3NF allows a non superkey determinant when the right side "
            "is a prime attribute, while BCNF requires every determinant to be a superkey.",
            "I remember the teaches example like this: teacher -> course breaks BCNF, so the table is "
            "split into course-teacher and student-teacher pairs. For the exam I also want to compare "
            "dependency preservation: 3NF synthesis keeps it, BCNF decomposition may lose it.",
        ],
    },
    {
        "course_id": 1,
        "owner_id": 4,
        "visibility": "private",
        "title": "Bob notes - BCNF checklist",
        "filename": "Bob-notes-BCNF-checklist.txt",
        "file_type": "txt",
        "paragraphs": [
            "Bob private checklist: for each functional dependency write down the determinant, mark it "
            "as superkey or not, then apply the BCNF rule.",
            "This note belongs to Bob only and must never appear in another student's retrieval results.",
        ],
    },
]


def build_bytes(item: dict) -> bytes:
    """按 file_type 生成真实文件字节。"""
    if item["file_type"] == "pdf":
        return make_pdf(item["title"], item["paragraphs"])
    if item["file_type"] == "pptx":
        return make_pptx(item["title"], item["paragraphs"])
    if item["file_type"] == "docx":
        return make_docx(item["title"], item["paragraphs"])
    return make_text(item["title"], item["paragraphs"])


def demo_materials() -> list[dict]:
    """返回演示资料：元数据 + 真实文件字节 + 抽取后的正文。"""
    items = []
    for source in DEMO_MATERIALS:
        data = build_bytes(source)
        items.append({**source, "data": data, "content": "\n\n".join(source["paragraphs"])})
    return items
