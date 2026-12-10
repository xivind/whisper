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
    VersionConflict,
)
from whisper.schemas import NoteCreate, NoteUpdate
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


def dialog_error(request, exc: DomainError) -> HTMLResponse:
    return render(request, "_error.html", error=str(exc),
                  status_code=STATUS[type(exc)],
                  headers={"HX-Retarget": "#dialogBody"})


def trash_list(request, *, error: str | None = None, message: str | None = None,
               status_code: int = 200) -> HTMLResponse:
    service = request.app.state.service
    return render(request, "_trash_list.html",
                  notes=service.list_notes(trash=True, limit=BOARD_LIMIT),
                  oob_trash_count=service.count_trash(), error=error,
                  status_code=status_code,
                  headers=toast(message) if message else None)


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


@router.get("/notes/{ref}/edit", response_class=HTMLResponse)
def edit_dialog(request: Request, ref: str):
    service = request.app.state.service
    try:
        note = service.get_note(ref)
    except DomainError as exc:
        return dialog_error(request, exc)
    return render(request, "_edit_dialog.html", note=note, draft=None, latest=None)


@router.post("/notes/{ref}", response_class=HTMLResponse)
async def update_note(request: Request, ref: str):
    service = request.app.state.service
    try:
        note = service.get_note(ref)
    except DomainError as exc:
        return dialog_error(request, exc)
    form = await request.form()
    draft = {
        "title": form_text(form, "title"),
        "body": form_text(form, "body"),
        "color": form_text(form, "color") or "default",
    }
    try:
        data = NoteUpdate.model_validate({
            "expected_version": form_text(form, "expected_version"),
            "title": draft["title"],
            "body": draft["body"],
            "color": draft["color"],
        })
    except ValidationError as exc:
        message = exc.errors()[0]["msg"].removeprefix("Value error, ")
        return render(request, "_edit_dialog.html", note=note, draft=draft,
                      latest=None, error=message, status_code=422,
                      headers={"HX-Retarget": "#dialogBody"})
    try:
        service.update_note(ref, data, actor="web")
    except VersionConflict as exc:
        return render(request, "_edit_dialog.html", note=exc.current, draft=draft,
                      latest=exc.current,
                      warning=("This note changed while you were editing. "
                               "The latest version is shown below."),
                      status_code=200, headers={"HX-Retarget": "#dialogBody"})
    except DomainError as exc:
        return dialog_error(request, exc)
    headers = {"HX-Trigger-After-Swap": json.dumps({"closeDialog": True}),
               **toast("Note saved.")}
    return render(request, "_grid.html",
                  notes=service.list_notes(limit=BOARD_LIMIT), q="",
                  oob_trash_count=service.count_trash(), headers=headers)


@router.get("/trash", response_class=HTMLResponse)
def trash(request: Request):
    service = request.app.state.service
    return render(request, "trash.html",
                  notes=service.list_notes(trash=True, limit=BOARD_LIMIT),
                  trash_count=service.count_trash())


@router.post("/trash/{ref}/restore", response_class=HTMLResponse)
def restore_note(request: Request, ref: str):
    service = request.app.state.service
    try:
        service.restore_note(ref, actor="web")
    except DomainError as exc:
        return trash_list(request, error=str(exc), status_code=STATUS[type(exc)])
    return trash_list(request, message="Note restored.")


@router.post("/trash/{ref}/purge", response_class=HTMLResponse)
def purge_note(request: Request, ref: str):
    service = request.app.state.service
    try:
        service.purge_note(ref, actor="web")
    except DomainError as exc:
        return trash_list(request, error=str(exc), status_code=STATUS[type(exc)])
    return trash_list(request, message="Note deleted forever.")


@router.post("/trash/empty", response_class=HTMLResponse)
def empty_trash(request: Request):
    service = request.app.state.service
    try:
        service.empty_trash(actor="web")
    except DomainError as exc:
        return trash_list(request, error=str(exc), status_code=STATUS[type(exc)])
    return trash_list(request, message="Trash emptied.")


@router.get("/health")
def health():
    try:
        database.execute_sql("SELECT 1")
    except Exception:
        return JSONResponse({"status": "unavailable"}, status_code=503)
    return {"status": "ok"}
