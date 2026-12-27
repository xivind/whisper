import asyncio
import json
from typing import Any

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from whisper.mcp_server import TOOL_NAMES, Tools, build_mcp
from whisper.schemas import NoteCreate

from .conftest import FIXED_NOW


def tools(service):
    return Tools(service)


def make(service, **values: Any):
    data: dict[str, Any] = {"body": "body", "author_type": "human", **values}
    return service.create_note(NoteCreate(**data), actor="mcp:test")


def test_every_tool_is_registered_with_a_description(service):
    mcp = build_mcp(service)
    registered = asyncio.run(mcp.list_tools())
    assert {tool.name for tool in registered} == set(TOOL_NAMES)
    assert all(tool.description and len(tool.description) > 20 for tool in registered)


def test_author_type_is_required_and_enum_constrained(service):
    mcp = build_mcp(service)
    tools = {t.name: t for t in asyncio.run(mcp.list_tools())}
    schema = tools["create_whisper"].input_schema
    assert "author_type" in schema["required"]
    text = json.dumps(schema)
    assert '"human"' in text and '"agent"' in text


def test_create_returns_a_note_out(service):
    note = tools(service).create_whisper(body="hello", author_type="agent", author_name="claude-code",
                                      title="T", color="yellow", extra={"k": 1})
    assert note.id and note.version == 1
    assert note.author_type.value == "agent" and note.color.value == "yellow"
    assert note.extra == {"k": 1}
    assert note.created_at == FIXED_NOW


def test_get_accepts_a_prefix(service):
    note = make(service, body="find me")
    assert tools(service).get_whisper(note.id[:3]).body == "find me"


def test_list_filters_and_search(service):
    make(service, body="BLÅ", color="green")
    make(service, body="other")
    found = tools(service).list_whispers(q="blå")
    assert [n.body for n in found] == ["BLÅ"]
    assert tools(service).list_whispers(color="green")[0].body == "BLÅ"


def test_update_requires_the_current_version(service):
    note = make(service, body="old")
    updated = tools(service).update_whisper(ref=note.id, expected_version=1, body="new")
    assert updated.body == "new" and updated.version == 2
    with pytest.raises(ToolError, match="changed since you read it"):
        tools(service).update_whisper(ref=note.id, expected_version=1, body="blind")


def test_delete_restore_and_purge(service):
    note = make(service, body="temp")
    trashed = tools(service).delete_whisper(ref=note.id)
    assert trashed.deleted_at is not None
    assert tools(service).restore_whisper(ref=note.id).deleted_at is None
    tools(service).delete_whisper(ref=note.id)
    message = tools(service).purge_whisper(ref=note.id)
    assert "deleted forever" in message
    with pytest.raises(ToolError, match="No whisper with that id."):
        tools(service).get_whisper(note.id)


def test_empty_trash_reports_the_count(service):
    first = make(service, body="a")
    second = make(service, body="b")
    tools(service).delete_whisper(ref=first.id)
    tools(service).delete_whisper(ref=second.id)
    assert "2 whispers" in tools(service).empty_trash()
    assert "0 whispers" in tools(service).empty_trash()


def test_domain_errors_become_tool_errors(service):
    with pytest.raises(ToolError, match="No whisper with that id."):
        tools(service).get_whisper("999999")
    with pytest.raises(ToolError, match="An id is 3 to 6 characters"):
        tools(service).get_whisper("zz")
    with pytest.raises(ToolError, match="A whisper needs a title or some text"):
        tools(service).create_whisper(body="   ", author_type="human")
    with pytest.raises(ToolError, match="No whisper with that id."):
        tools(service).delete_whisper("999999")
    with pytest.raises(ToolError, match="No whisper with that id."):
        tools(service).restore_whisper("999999")
    with pytest.raises(ToolError, match="No whisper with that id."):
        tools(service).purge_whisper("999999")


def test_an_ambiguous_prefix_lists_the_candidates(service, monkeypatch):
    ids = iter(["jd3aaa", "jd3bbb"])
    monkeypatch.setattr("whisper.service.new_id", lambda: next(ids))
    make(service, body="one")
    make(service, body="two", title="Plans")
    with pytest.raises(ToolError) as exc:
        tools(service).get_whisper("jd3")
    assert "jd3aaa" in str(exc.value) and "jd3bbb (Plans)" in str(exc.value)


def test_the_mcp_endpoint_is_mounted(client):
    response = client.get("/mcp")
    assert response.status_code == 405
    assert response.headers["allow"] == "POST"

    initialize = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "test", "version": "1"},
        },
    }
    response = client.post(
        "/mcp",
        json=initialize,
        headers={"accept": "application/json, text/event-stream"},
    )
    assert response.status_code == 200
    assert "serverInfo" in response.text
    assert "whisper" in response.text


def test_get_activity_returns_30_days(service):
    note = make(service, author_type="agent")
    tools(service).delete_whisper(ref=note.id)
    days = tools(service).get_activity()
    assert len(days) == 30
    assert (days[-1].created_agent, days[-1].deleted_agent) == (1, 1)
    assert (days[-1].created_human, days[-1].deleted_human) == (0, 0)


def test_get_activity_has_its_description(service):
    from whisper.mcp_server import TOOL_DESCRIPTIONS

    assert TOOL_DESCRIPTIONS["get_activity"] == (
        "Whispers created and deleted per day over the last 30 days, split into agents and humans.")


def test_a_title_only_note_and_clearing_the_text(service):
    registered = asyncio.run(build_mcp(service).list_tools())
    schema = next(t for t in registered if t.name == "create_whisper").input_schema
    assert "body" not in schema["required"]
    note = tools(service).create_whisper(author_type="agent", title="T")
    assert (note.title, note.body) == ("T", "")
    note = tools(service).update_whisper(ref=note.id, expected_version=1, body="B")
    note = tools(service).update_whisper(ref=note.id, expected_version=2, body="")
    assert (note.title, note.body, note.version) == ("T", "", 3)


def test_the_descriptions_tell_agents_the_title_or_body_rule(service):
    described = {t.name: t.description for t in asyncio.run(build_mcp(service).list_tools())}
    assert "A whisper needs a title or a body." in described["create_whisper"]
    assert "An empty body clears the text" in described["update_whisper"]


def test_agents_never_meet_the_word_note(service):
    for tool in asyncio.run(build_mcp(service).list_tools()):
        assert "note" not in json.dumps(tool.model_dump(), default=str).lower(), tool.name
