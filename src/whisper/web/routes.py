import json

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import ValidationError

from whisper.db import database
from whisper.errors import (
    AmbiguousId,
    DomainError,
    InvalidId,
    NoteInTrash,
    NoteNotFound,
    NoteNotInTrash,
)
from whisper.schemas import NoteCreate
from whisper.service import BOARD_LIMIT
from whisper.templating import render

router = APIRouter()

STATUS: dict[type[DomainError], int] = {
    InvalidId: 400,
    AmbiguousId: 400,
    NoteInTrash: 400,
    NoteNotInTrash: 400,
    NoteNotFound: 404,
}


def form_text(form, name: str) -> str:
    value = form.get(name)
    return value if isinstance(value, str) else ""


def error_response(request, exc: DomainError, *, fragment: bool) -> HTMLResponse:
    code = STATUS[type(exc)]
    service = request.app.state.service
    if fragment:
        return render(request, "_grid.html", notes=service.list_notes(limit=BOARD_LIMIT),
                      q="", error=str(exc), status_code=code)
    return render(request, "_board.html", notes=service.list_notes(limit=BOARD_LIMIT),
                  q="", error=str(exc), status_code=code)


def toast(message: str) -> dict:
    return {"HX-Trigger": json.dumps({"toast": {"message": message, "kind": "success"}})}


@router.get("/", response_class=HTMLResponse)
def board(request: Request):
    service = request.app.state.service
    return render(request, "board.html",
                  notes=service.list_notes(limit=BOARD_LIMIT),
                  trash_count=service.count_trash(), q="")


@router.get("/notes", response_class=HTMLResponse)
def notes(request: Request):
    service = request.app.state.service
    q = request.query_params.get("q", "").strip()
    return render(request, "_grid.html",
                  notes=service.list_notes(q=q or None, limit=BOARD_LIMIT), q=q)


@router.post("/notes", response_class=HTMLResponse)
async def create_note(request: Request):
    service = request.app.state.service
    form = await request.form()
    draft = {
        "title": form_text(form, "title"),
        "body": form_text(form, "body"),
        "color": form_text(form, "color") or "default",
    }
    try:
        data = NoteCreate(
            title=draft["title"],
            body=draft["body"],
            author_type=form_text(form, "author_type") or "human",
            author_name=form_text(form, "author_name") or None,
            color=draft["color"],
        )
    except ValidationError as exc:
        message = exc.errors()[0]["msg"].removeprefix("Value error, ")
        return render(request, "_board.html",
                      notes=service.list_notes(limit=BOARD_LIMIT), q="",
                      error=message, draft=draft, status_code=422)
    try:
        service.create_note(data, actor="web")
    except DomainError as exc:
        return error_response(request, exc, fragment=False)
    return render(request, "_board.html",
                  notes=service.list_notes(limit=BOARD_LIMIT), q="",
                  headers=toast("Note added."))


@router.post("/notes/{ref}/delete", response_class=HTMLResponse)
def delete_note(request: Request, ref: str):
    service = request.app.state.service
    try:
        service.delete_note(ref, actor="web")
    except DomainError as exc:
        return error_response(request, exc, fragment=True)
    return render(request, "_grid.html",
                  notes=service.list_notes(limit=BOARD_LIMIT), q="",
                  oob_trash_count=service.count_trash(),
                  headers=toast("Note moved to the trash."))


@router.get("/health")
def health():
    try:
        database.execute_sql("SELECT 1")
    except Exception:
        return JSONResponse({"status": "unavailable"}, status_code=503)
    return {"status": "ok"}
