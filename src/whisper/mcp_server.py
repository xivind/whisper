from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import ValidationError

from whisper.errors import DomainError
from whisper.schemas import ActivityDay, AuthorType, Color, NoteCreate, NoteOut, NoteUpdate
from whisper.service import Service

TOOL_NAMES = ("create_note", "get_note", "list_notes", "update_note",
              "delete_note", "restore_note", "purge_note", "empty_trash", "get_activity")

TOOL_DESCRIPTIONS = {
    "create_note": "Add a note, called a whisper on the web page, to the shared board. author_type must be 'human' or 'agent'. "
                   "A note needs a title or a body. "
                   "The id is 6 characters; delete moves a note to a 48-hour trash.",
    "get_note": "Read one note by its id or a unique prefix of 3+ characters. "
                "Read before updating: update_note needs the current version.",
    "list_notes": "List notes, each called a whisper on the web page, on the shared board, newest updated first. Search q matches "
                  "title and body case-insensitively. Set trash=true to list the trash.",
    "update_note": "Change a note's title, body, color or extra. expected_version is required "
                   "and must come from get_note; a stale version is refused, never overwritten. "
                   "An empty body clears the text; a note must keep a title or a body.",
    "delete_note": "Move a note to the trash. It is purged automatically after 48 hours; "
                   "restore_note brings it back.",
    "restore_note": "Restore a note from the trash to the board.",
    "purge_note": "Delete a trashed note forever. This cannot be undone.",
    "empty_trash": "Delete every note in the trash forever. This cannot be undone.",
    "get_activity": "Notes created and deleted per day over the last 30 days, split into "
                    "agents and humans.",
}


def _message(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        return exc.errors()[0]["msg"].removeprefix("Value error, ")
    return str(exc)


class Tools:
    def __init__(self, service: Service) -> None:
        self.service = service

    def create_note(self, author_type: AuthorType, body: str = "", title: str | None = None,
                    author_name: str | None = None, color: Color = Color.default,
                    extra: dict[str, Any] | None = None) -> NoteOut:
        try:
            data = NoteCreate(body=body, author_type=author_type, title=title,
                              author_name=author_name, color=color, extra=extra)
            return self.service.create_note(data, actor=f"mcp:{author_name or 'agent'}")
        except (DomainError, ValidationError) as exc:
            raise ToolError(_message(exc)) from exc

    def get_note(self, ref: str) -> NoteOut:
        try:
            return self.service.get_note(ref)
        except (DomainError, ValidationError) as exc:
            raise ToolError(_message(exc)) from exc

    def list_notes(self, q: str | None = None, color: Color | None = None,
                   author_type: AuthorType | None = None, trash: bool = False,
                   limit: int = 100, offset: int = 0) -> list[NoteOut]:
        try:
            return self.service.list_notes(q=q, color=color, author_type=author_type,
                                           trash=trash, limit=limit, offset=offset)
        except (DomainError, ValidationError) as exc:
            raise ToolError(_message(exc)) from exc

    def update_note(self, ref: str, expected_version: int, title: str | None = None,
                    body: str | None = None, color: Color | None = None,
                    extra: dict[str, Any] | None = None) -> NoteOut:
        try:
            data = NoteUpdate(expected_version=expected_version, title=title, body=body,
                              color=color, extra=extra)
            return self.service.update_note(ref, data, actor="mcp:agent")
        except (DomainError, ValidationError) as exc:
            raise ToolError(_message(exc)) from exc

    def delete_note(self, ref: str) -> NoteOut:
        try:
            return self.service.delete_note(ref, actor="mcp:agent", by=AuthorType.agent)
        except (DomainError, ValidationError) as exc:
            raise ToolError(_message(exc)) from exc

    def restore_note(self, ref: str) -> NoteOut:
        try:
            return self.service.restore_note(ref, actor="mcp:agent")
        except (DomainError, ValidationError) as exc:
            raise ToolError(_message(exc)) from exc

    def purge_note(self, ref: str) -> str:
        try:
            note = self.service.get_note(ref)
            self.service.purge_note(note.id, actor="mcp:agent")
            return f"Whisper {note.id} deleted forever."
        except (DomainError, ValidationError) as exc:
            raise ToolError(_message(exc)) from exc

    def empty_trash(self) -> str:
        try:
            count = self.service.empty_trash(actor="mcp:agent")
            return f"{count} {'whisper' if count == 1 else 'whispers'} deleted forever."
        except (DomainError, ValidationError) as exc:
            raise ToolError(_message(exc)) from exc

    def get_activity(self) -> list[ActivityDay]:
        return self.service.get_activity()


def build_mcp(service: Service) -> MCPServer:
    mcp = MCPServer("whisper")
    bound = Tools(service)
    for name in TOOL_NAMES:
        mcp.add_tool(getattr(bound, name), name=name, description=TOOL_DESCRIPTIONS[name])
    return mcp
