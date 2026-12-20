"""Tarayıcıya özel öğrenci alanı. Pilot şeması ve deney arşivi kullanılmaz."""

import io
import re
import secrets
from contextlib import contextmanager
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from .config import settings
from .database import _connection

router = APIRouter(prefix="/student")
Short = Annotated[str, Field(max_length=160)]
COOKIE = "semsiye_student"
LIMIT = 2_000_000


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    level: Short = ""
    department: Short = ""
    gpa: Short = ""
    language: Short = ""
    exams: Short = ""
    countries: Short = ""
    areas: Short = ""
    budget: Short = ""
    target: Literal["", "Lisans", "Yüksek lisans", "Doktora"] = ""


class Approval(BaseModel):
    profile: Profile
    approved: Literal[True]


class Task(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=300)
    kind: Literal["Belge", "Dil sınavı", "Başvuru", "Burs"]
    goal: date | None = None
    offer: Short = ""
    done: bool = False


@contextmanager
def private(request, response, *, create=False):
    response.headers["Cache-Control"] = "no-store"
    owner = request.cookies.get(COOKIE, "")
    if not re.fullmatch("[a-f0-9]{64}", owner):
        if not create:
            raise HTTPException(403, "Öğrenci alanını yeniden açın.")
        owner = secrets.token_hex(32)
        response.set_cookie(COOKIE, owner, httponly=True, samesite="strict",
                            path="/api/student", max_age=31536000)
    path = settings.database_file.with_suffix(".students.sqlite3")
    path.parent.mkdir(parents=True, exist_ok=True)
    with _connection(path, "rwc") as db, db:
        db.execute("BEGIN")
        db.execute("CREATE TABLE IF NOT EXISTS profiles(owner TEXT PRIMARY KEY, body TEXT NOT NULL)")
        db.execute("""CREATE TABLE IF NOT EXISTS tasks(
            id INTEGER PRIMARY KEY, owner TEXT NOT NULL, body TEXT NOT NULL)""")
        yield db, owner


@router.get("")
def workspace(request: Request, response: Response):
    with private(request, response, create=True) as (db, owner):
        row = db.execute("SELECT body FROM profiles WHERE owner=?", (owner,)).fetchone()
        tasks = [dict(id=i, **Task.model_validate_json(body).model_dump())
                 for i, body in db.execute("SELECT id,body FROM tasks WHERE owner=?", (owner,))]
        return dict(profile=Profile.model_validate_json(row[0]) if row else None,
                    tasks=sorted(tasks, key=lambda t: (t["goal"] or date.max, t["id"])))


@router.put("/profile")
def save(data: Approval, request: Request, response: Response):
    if not any(data.profile.model_dump().values()):
        raise HTTPException(422, "En az bir alan doldurun.")
    if data.profile.gpa:
        value = data.profile.gpa.replace(",", ".")
        match = re.fullmatch(r"(\d{1,3}(?:\.\d+)?)\s*(?:/\s*([1-9]\d{0,2}))?", value)
        if not match or float(match[1]) > int(match[2] or 100):
            raise HTTPException(422, "Not ortalaması veya ölçek geçersiz.")
    with private(request, response) as (db, owner):
        db.execute("INSERT INTO profiles VALUES(?,?) ON CONFLICT(owner) DO UPDATE SET body=excluded.body",
                   (owner, data.profile.model_dump_json()))
    return data.profile


@router.post("/tasks")
def create_task(task: Task, request: Request, response: Response):
    with private(request, response) as (db, owner):
        cur = db.execute("INSERT INTO tasks(owner,body) VALUES(?,?)", (owner, task.model_dump_json()))
        return dict(id=cur.lastrowid, **task.model_dump())


@router.put("/tasks/{task_id}")
def edit_task(task_id: int, task: Task, request: Request, response: Response):
    with private(request, response) as (db, owner):
        if not db.execute("UPDATE tasks SET body=? WHERE id=? AND owner=?",
                          (task.model_dump_json(), task_id, owner)).rowcount:
            raise HTTPException(404, "Görev bulunamadı.")
    return dict(id=task_id, **task.model_dump())


@router.delete("/tasks/{task_id}")
def delete_task(task_id: int, request: Request, response: Response):
    with private(request, response) as (db, owner):
        if not db.execute("DELETE FROM tasks WHERE id=? AND owner=?", (task_id, owner)).rowcount:
            raise HTTPException(404, "Görev bulunamadı.")
    return {"deleted": True}


LABELS = {
    "level": ("eğitim düzeyi", "eğitim seviyesi", "education", "degree"),
    "department": ("bölüm", "department", "major"),
    "gpa": ("not ortalaması", "gpa", "agno", "gano"),
    "language": ("dil", "dil seviyesi", "language", "languages"),
    "exams": ("sınav puanları", "sınavlar", "exams"),
    "countries": ("ülkeler", "hedef ülkeler", "countries"),
    "areas": ("ilgi alanları", "alanlar", "interests"),
    "budget": ("bütçe", "budget"),
}


def extract(data):
    from pypdf import PdfReader

    try:
        pdf = PdfReader(io.BytesIO(data))
        if pdf.is_encrypted or len(pdf.pages) > 5:
            return {}
        lines = [line for page in pdf.pages for line in page.extract_text().splitlines()]
    except Exception:  # Bozuk belgeler ayrıştırıcıya özgü hatalarla dönebilir.
        return {}
    candidates = {}
    for line in lines:
        pair = re.fullmatch(r"\s*([^:]{2,32})\s*:\s*(.{1,160})", line)
        if pair:
            label = pair[1].strip().lower().replace("i\u0307", "i")
            for key, names in LABELS.items():
                if label in names and pair[2].strip():
                    candidates.setdefault(key, set()).add(pair[2].strip())
    return {k: next(iter(v)) for k, v in candidates.items() if len(v) == 1}


@router.post("/preview")
async def preview(request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    if request.headers.get("content-type", "application/pdf").split(";")[0] != "application/pdf":
        raise HTTPException(415, "PDF dosyası seçin.")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > LIMIT:
            raise HTTPException(413, "En fazla 2 MB PDF yükleyin veya elle girin.")
        data.extend(chunk)
    if not data.startswith(b"%PDF-"):
        raise HTTPException(422, "PDF okunamadı. Elle giriş yapabilirsiniz.")
    return await run_in_threadpool(extract, data)
