from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse

from whisper.db import database
from whisper.templating import render

router = APIRouter()


@router.get("/", response_class=HTMLResponse)
def board(request: Request):
    return render(request, "board.html", notes=[], trash_count=0, q="")


@router.get("/health")
def health():
    try:
        database.execute_sql("SELECT 1")
    except Exception:
        return JSONResponse({"status": "unavailable"}, status_code=503)
    return {"status": "ok"}
