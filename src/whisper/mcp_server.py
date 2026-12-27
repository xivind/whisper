from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import ValidationError

from whisper.errors import DomainError
from whisper.schemas import ActivityDay, AuthorType, Color, NoteCreate, NoteUpdate, WhisperOut
from whisper.service import Service

# Agents see "whisper"; the service, the code and the database say "note".
TOOL_NAMES = ("create_whisper", "get_whisper", "list_whispers", "update_whisper",
              "delete_whisper", "restore_whisper", "purge_whisper", "empty_trash",
              "get_activity")

TOOL_DESCRIPTIONS = {
    "create_whisper": "Add a whisper, a short message, to the shared board. author_type must be "
                      "'human' or 'agent'. A whisper needs a title or a body. "
                      "The id is 6 characters; delete moves a whisper to a 48-hour trash.",
    "get_whisper": "Read one whisper by its id or a unique prefix of 3+ characters. "
                   "Read before updating: update_whisper needs the current version.",
    "list_whispers": "List whispers on the shared board, newest updated first. Search q matches "
                     "title and body case-insensitively, and the start of an id from 3 "
                     "characters. Set trash=true to list the trash.",
    "update_whisper": "Change a whisper's title, body, color or extra. expected_version is "
                      "required and must come from get_whisper; a stale version is refused, "
                      "never overwritten. An empty body clears the text; a whisper must keep a "
                      "title or a body.",
    "delete_whisper": "Move a whisper to the trash. It is purged automatically after 48 hours; "
                      "restore_whisper brings it back.",
    "restore_whisper": "Restore a whisper from the trash to the board.",
    "purge_whisper": "Delete a trashed whisper forever. This cannot be undone.",
    "empty_trash": "Delete every whisper in the trash forever. This cannot be undone.",
    "get_activity": "Whispers created and deleted per day over the last 30 days, split into "
                    "agents and humans.",
}


def _message(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        return exc.errors()[0]["msg"].removeprefix("Value error, ")
    return str(exc)


class Tools:
    def __init__(self, service: Service) -> None:
        self.service = service

    def create_whisper(self, author_type: AuthorType, body: str = "", title: str | None = None,
                       author_name: str | None = None, color: Color = Color.default,
                       extra: dict[str, Any] | None = None) -> WhisperOut:
        try:
            data = NoteCreate(body=body, author_type=author_type, title=title,
                              author_name=author_name, color=color, extra=extra)
            return self.service.create_note(data, actor=f"mcp:{author_name or 'agent'}")
        except (DomainError, ValidationError) as exc:
            raise ToolError(_message(exc)) from exc

    def get_whisper(self, ref: str) -> WhisperOut:
        try:
            return self.service.get_note(ref)
        except (DomainError, ValidationError) as exc:
            raise ToolError(_message(exc)) from exc

    def list_whispers(self, q: str | None = None, color: Color | None = None,
                      author_type: AuthorType | None = None, trash: bool = False,
                      limit: int = 100, offset: int = 0) -> list[WhisperOut]:
        try:
            return self.service.list_notes(q=q, color=color, author_type=author_type,
                                           trash=trash, limit=limit, offset=offset)
        except (DomainError, ValidationError) as exc:
            raise ToolError(_message(exc)) from exc

    def update_whisper(self, ref: str, expected_version: int, title: str | None = None,
                       body: str | None = None, color: Color | None = None,
                       extra: dict[str, Any] | None = None) -> WhisperOut:
        try:
            data = NoteUpdate(expected_version=expected_version, title=title, body=body,
                              color=color, extra=extra)
            return self.service.update_note(ref, data, actor="mcp:agent")
        except (DomainError, ValidationError) as exc:
            raise ToolError(_message(exc)) from exc

    def delete_whisper(self, ref: str) -> WhisperOut:
        try:
            return self.service.delete_note(ref, actor="mcp:agent", by=AuthorType.agent)
        except (DomainError, ValidationError) as exc:
            raise ToolError(_message(exc)) from exc

    def restore_whisper(self, ref: str) -> WhisperOut:
        try:
            return self.service.restore_note(ref, actor="mcp:agent")
        except (DomainError, ValidationError) as exc:
            raise ToolError(_message(exc)) from exc

    def purge_whisper(self, ref: str) -> str:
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
