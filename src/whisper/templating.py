from pathlib import Path
from typing import Any, cast

from fastapi.templating import Jinja2Templates
from jinja2 import TemplateRuntimeError

from whisper.web.filters import ago, copy_text, purges_in, utc

TEMPLATES = Path(__file__).resolve().parent / "templates"
STATIC = Path(__file__).resolve().parent / "static"
templates = Jinja2Templates(directory=TEMPLATES)
templates.env.filters.update(
    {"ago": ago, "utc": utc, "purges_in": purges_in, "copy_text": copy_text}
)
templates.env.policies["urlize.target"] = "_blank"  # links open in a new tab


def _missing_icon(name: str) -> None:
    raise TemplateRuntimeError(f"unknown icon: {name}")


templates.env.globals["missing_icon"] = cast(Any, _missing_icon)


def render(request, name, *, status_code: int = 200, headers: dict | None = None, **context):
    return templates.TemplateResponse(
        request,
        name,
        {
            "now": request.app.state.clock(),
            "tz": request.app.state.settings.tz,
            **context,
        },
        status_code=status_code,
        headers=headers,
    )
