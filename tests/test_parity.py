import pytest
from mcp.server.mcpserver.exceptions import ToolError

from whisper.mcp_server import TOOL_NAMES, Tools
from whisper.schemas import NoteCreate, NoteUpdate
from whisper.service import Service


def create_via_web(client, body="shared body", **data):
    response = client.post("/notes", data={"body": body, "author_type": "human", **data})
    assert response.status_code == 200
    return response


def test_a_web_note_is_identical_through_mcp(client, web_service):
    create_via_web(client, body="from the web", title="Title")
    note = web_service.list_notes()[0]
    read = Tools(web_service).get_whisper(note.id)
    assert (read.title, read.body, read.author_type, read.color, read.version) == \
           (note.title, note.body, note.author_type, note.color, note.version)


def test_an_mcp_note_is_identical_on_the_web(client, web_service):
    note = Tools(web_service).create_whisper(body="from an agent", author_type="agent",
                                          author_name="opencode")
    html = client.get("/").text
    assert "from an agent" in html and note.id in html


def test_both_surfaces_refuse_a_stale_update_without_overwriting(client, web_service):
    note = web_service.create_note(NoteCreate(body="v1", author_type="human"), actor="web")
    web_service.update_note(note.id, NoteUpdate(expected_version=1, body="v2"), actor="web")
    web = client.post(f"/notes/{note.id}", data={"expected_version": "1", "title": "",
                                                 "body": "draft", "color": "default"})
    assert web.status_code == 200
    with pytest.raises(ToolError) as exc:
        Tools(web_service).update_whisper(ref=note.id, expected_version=1, body="blind")
    # Both surfaces refuse and neither overwrites. The web dialog uses its designed
    # warning (design line 428) and exposes the current version for a deliberate retry;
    # the tool returns the domain message. The wording differs by design, not by drift.
    assert "This whisper changed while you were editing" in web.text
    assert 'name="expected_version" value="2"' in web.text
    assert "changed since you read it" in str(exc.value)
    assert web_service.get_note(note.id).body == "v2"


def test_delete_restore_and_purge_agree_across_surfaces(client, web_service):
    note = Tools(web_service).create_whisper(body="cross", author_type="human")
    client.post(f"/notes/{note.id}/delete")
    assert "cross" in client.get("/trash").text
    assert Tools(web_service).get_whisper(note.id).deleted_at is not None
    client.post(f"/trash/{note.id}/restore")
    assert Tools(web_service).get_whisper(note.id).deleted_at is None
    client.post(f"/notes/{note.id}/delete")
    Tools(web_service).purge_whisper(ref=note.id)
    assert client.get("/trash").status_code == 200
    assert note.id not in client.get("/trash").text


def test_both_adapters_call_the_same_service_object(client, web_service, monkeypatch):
    calls = []
    original = web_service.create_note

    def spy(*args, **kwargs):
        calls.append(kwargs["actor"])
        return original(*args, **kwargs)

    monkeypatch.setattr(web_service, "create_note", spy)
    client.post("/notes", data={"body": "web", "author_type": "human"})
    Tools(web_service).create_whisper(body="mcp", author_type="agent")
    assert calls == ["web", "mcp:agent"]


def test_both_surfaces_expose_the_same_operation_set(app):
    # FastAPI 0.166 wraps included routers in an object without .path, so read the
    # generated OpenAPI paths instead of walking app.routes.
    paths = set(app.openapi()["paths"])
    assert {"/notes", "/notes/{ref}/edit", "/notes/{ref}", "/notes/{ref}/delete",
            "/trash", "/trash/{ref}/restore", "/trash/{ref}/purge",
            "/trash/empty"} <= paths
    public = {name for name in dir(Tools) if not name.startswith("_")}
    assert public == set(TOOL_NAMES)
    service_ops = {name for name in dir(Service) if not name.startswith("_")}
    # Agents see "whisper" where the service says "note" (CLAUDE.md, Naming).
    assert {name.replace("whisper", "note") for name in TOOL_NAMES} == \
        service_ops - {"purge_expired", "count_trash"}


def test_activity_is_the_same_on_both_surfaces(client, web_service):
    create_via_web(client, body="from the web")
    web_note = web_service.list_notes()[0]
    client.post(f"/notes/{web_note.id}/delete")
    tools = Tools(web_service)
    agent_note = tools.create_whisper(body="from an agent", author_type="agent")
    tools.delete_whisper(agent_note.id)
    days = tools.get_activity()
    assert days == web_service.get_activity()
    today = days[-1]
    assert (today.created_human, today.deleted_human) == (1, 1)
    assert (today.created_agent, today.deleted_agent) == (1, 1)


def test_both_surfaces_refuse_an_empty_note_with_the_same_text(client, web_service):
    text = "A whisper needs a title or some text."
    web = client.post("/notes", data={"title": " ", "body": " "})
    assert web.status_code == 422 and text in web.text
    with pytest.raises(ToolError) as exc:
        Tools(web_service).create_whisper(author_type="agent", title=" ", body=" ")
    assert str(exc.value) == text
    assert web_service.list_notes() == []

    note = Tools(web_service).create_whisper(author_type="agent", title="T")
    web = client.post(f"/notes/{note.id}", data={"expected_version": "1", "title": "",
                                                 "body": "", "color": "default"})
    assert web.status_code == 422 and text in web.text
    with pytest.raises(ToolError) as exc:
        Tools(web_service).update_whisper(ref=note.id, expected_version=1, title="")
    assert str(exc.value) == text
    assert web_service.get_note(note.id) == note
