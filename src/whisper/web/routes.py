import hashlib
import json

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import ValidationError

from whisper.errors import (
    AmbiguousId,
    DomainError,
    EmptyNote,
    InvalidId,
    NoteInTrash,
    NoteNotFound,
    NoteNotInTrash,
    VersionConflict,
)
from whisper.schemas import AuthorType, NoteCreate, NoteUpdate
from whisper.service import BOARD_LIMIT
from whisper.templating import render
from whisper.web.activity import chart
from whisper.web.filters import ago

router = APIRouter()

STATUS: dict[type[DomainError], int] = {
    InvalidId: 400,
    AmbiguousId: 400,
    NoteInTrash: 400,
    NoteNotInTrash: 400,
    NoteNotFound: 404,
    EmptyNote: 422,
}

# A response aimed at the dialog replaces what is inside #dialogBody. The swap must be
# stated: the requesting form's own hx-swap="outerHTML" would replace #dialogBody itself.
TO_DIALOG = {"HX-Retarget": "#dialogBody", "HX-Reswap": "innerHTML"}


def validation_message(exc: ValidationError) -> str:
    return exc.errors()[0]["msg"].removeprefix("Value error, ")


def toast(message: str) -> dict:
    return {"HX-Trigger": json.dumps({"toast": {"message": message, "kind": "success"}})}


def board_values(request: Request, q: str) -> dict:
    """What the grid shows, plus a fingerprint the 5-second poll sends back.

    The fingerprint covers everything the grid renders that can change: which notes,
    their versions and colours, their relative times, the trash count, and the activity
    graph's days (swapped out-of-band with the grid).
    """
    service = request.app.state.service
    notes = service.list_notes(q=q or None, limit=BOARD_LIMIT)
    trash_count = service.count_trash()
    now, tz = request.app.state.clock(), request.app.state.settings.tz
    digest = hashlib.sha256(f"{q}\n{trash_count}".encode())
    for note in notes:
        digest.update(f"\n{note.id} {note.version} {ago(note.updated_at, now, tz)}".encode())
    days = service.get_activity()
    for day in days:
        digest.update(f"\n{day.model_dump_json()}".encode())
    return {"notes": notes, "q": q, "trash_count": trash_count, "activity": chart(days),
            "fp": digest.hexdigest()[:16]}


def grid(request: Request, q: str, *, template: str = "_grid.html", status_code: int = 200,
         headers: dict | None = None, **context) -> HTMLResponse:
    values = board_values(request, q)
    return render(request, template, **values, oob_trash_count=values["trash_count"],
                  status_code=status_code, headers=headers, **context)


def dialog_error(request: Request, exc: DomainError) -> HTMLResponse:
    return render(request, "_error.html", error=str(exc), status_code=STATUS[type(exc)],
                  headers=TO_DIALOG)


def edit_dialog_again(request: Request, *, note, draft: dict, status_code: int,
                      error: str | None = None, warning: str | None = None,
                      latest=None) -> HTMLResponse:
    """The edit dialog re-rendered with the human's draft, so no draft is lost."""
    return render(request, "_edit_dialog.html", note=note, draft=draft, latest=latest,
                  error=error, warning=warning, status_code=status_code, headers=TO_DIALOG)


def trash_list(request: Request, *, error: str | None = None, message: str | None = None,
               status_code: int = 200) -> HTMLResponse:
    service = request.app.state.service
    return render(request, "_trash_list.html",
                  notes=service.list_notes(trash=True, limit=BOARD_LIMIT),
                  oob_trash_count=service.count_trash(), error=error,
                  status_code=status_code,
                  headers=toast(message) if message else None)


@router.get("/", response_class=HTMLResponse)
def board(request: Request):
    return render(request, "board.html", **board_values(request, ""))


@router.get("/notes", response_class=HTMLResponse)
def notes(request: Request):
    q = request.query_params.get("q", "").strip()
    values = board_values(request, q)
    if request.query_params.get("fp") == values["fp"]:
        return Response(status_code=204)  # the poll's grid is current; keep focus and selection
    return render(request, "_grid.html", **values, oob_trash_count=values["trash_count"])


@router.post("/notes", response_class=HTMLResponse)
def create_note(request: Request, title: str = Form(""), body: str = Form(""),
                color: str = Form("default"), q: str = Form("")):
    service = request.app.state.service
    q = q.strip()
    draft = {"title": title, "body": body, "color": color}
    try:
        # The web page always writes as a human; only MCP callers declare a type.
        data = NoteCreate(title=title, body=body, author_type=AuthorType.human, color=color)
    except ValidationError as exc:
        return grid(request, q, template="_board.html", error=validation_message(exc),
                    draft=draft, status_code=422)
    service.create_note(data, actor="web")
    return grid(request, q, template="_board.html", headers=toast("Whisper added."))


@router.post("/notes/{ref}/delete", response_class=HTMLResponse)
def delete_note(request: Request, ref: str, q: str = Form("")):
    service = request.app.state.service
    q = q.strip()
    try:
        service.delete_note(ref, actor="web", by=AuthorType.human)
    except DomainError as exc:
        return grid(request, q, error=str(exc), status_code=STATUS[type(exc)])
    return grid(request, q, headers=toast("Whisper moved to the trash."))


@router.get("/notes/{ref}", response_class=HTMLResponse)
def view_note(request: Request, ref: str):
    try:
        note = request.app.state.service.get_note(ref)
    except DomainError as exc:
        return dialog_error(request, exc)
    return render(request, "_view_dialog.html", note=note)


@router.get("/notes/{ref}/edit", response_class=HTMLResponse)
def edit_dialog(request: Request, ref: str):
    try:
        note = request.app.state.service.get_note(ref)
    except DomainError as exc:
        return dialog_error(request, exc)
    return render(request, "_edit_dialog.html", note=note, draft=None, latest=None)


@router.post("/notes/{ref}", response_class=HTMLResponse)
def update_note(request: Request, ref: str, expected_version: str = Form(""),
                title: str = Form(""), body: str = Form(""), color: str = Form("default"),
                q: str = Form("")):
    service = request.app.state.service
    q = q.strip()
    draft = {"title": title, "body": body, "color": color}
    try:
        note = service.get_note(ref)
    except DomainError as exc:
        return edit_dialog_again(request, note=None, draft=draft, error=str(exc),
                                 status_code=STATUS[type(exc)])
    try:
        data = NoteUpdate.model_validate({"expected_version": expected_version, "title": title,
                                          "body": body, "color": color})
    except ValidationError as exc:
        return edit_dialog_again(request, note=note, draft=draft,
                                 error=validation_message(exc), status_code=422)
    try:
        service.update_note(ref, data, actor="web")
    except VersionConflict as exc:
        return edit_dialog_again(request, note=exc.current, draft=draft, latest=exc.current,
                                 warning=("This whisper changed while you were editing. "
                                          "The latest version is shown below."),
                                 status_code=200)
    except (NoteInTrash, EmptyNote) as exc:
        return edit_dialog_again(request, note=note, draft=draft, error=str(exc),
                                 status_code=STATUS[type(exc)])
    except DomainError as exc:
        return edit_dialog_again(request, note=None, draft=draft, error=str(exc),
                                 status_code=STATUS[type(exc)])
    headers = {"HX-Trigger-After-Swap": json.dumps({"closeDialog": True}),
               **toast("Whisper saved.")}
    return grid(request, q, headers=headers)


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
    return trash_list(request, message="Whisper restored.")


@router.post("/trash/{ref}/purge", response_class=HTMLResponse)
def purge_note(request: Request, ref: str):
    service = request.app.state.service
    try:
        service.purge_note(ref, actor="web")
    except DomainError as exc:
        return trash_list(request, error=str(exc), status_code=STATUS[type(exc)])
    return trash_list(request, message="Whisper deleted forever.")


@router.post("/trash/empty", response_class=HTMLResponse)
def empty_trash(request: Request):
    request.app.state.service.empty_trash(actor="web")
    return trash_list(request, message="Trash emptied.")
