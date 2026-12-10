from datetime import timedelta

import pytest

from whisper.schemas import NoteCreate

from .conftest import FIXED_NOW


def make(service, **values: str):
    payload = {"body": "body", "author_type": "human"}
    payload.update(values)
    data = NoteCreate.model_validate(payload)
    return service.create_note(data, actor="web")


def test_the_empty_board_explains_itself(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "No notes yet. Write one above, or connect an agent to" in response.text
    assert "/mcp" in response.text


def test_the_board_lists_newest_first_and_escapes_html(client, web_service, clock):
    older = make(web_service, title="Older", body="one")
    clock.advance(minutes=1)
    newer = make(web_service, title="Newer", body="<script>alert(1)</script>")
    html = client.get("/").text
    assert html.index("Newer") < html.index("Older")
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert older.id in html and newer.id in html


def test_a_card_shows_the_author_badge_and_short_id(client, web_service):
    note = make(web_service, author_type="agent", author_name="claude-code", color="yellow")
    html = client.get("/").text
    assert "Agent" in html and "claude-code" in html
    assert note.id in html
    assert "note-yellow" in html
    assert f'data-copy="{note.id}"' in html


def test_create_returns_the_refreshed_board(client, web_service):
    response = client.post("/notes", data={"body": "from the composer", "author_type": "human",
                                           "color": "green"})
    assert response.status_code == 200
    assert "from the composer" in response.text
    assert len(web_service.list_notes()) == 1


def test_create_rejects_a_blank_body_inline(client):
    response = client.post("/notes", data={"body": "   ", "author_type": "human"})
    assert response.status_code == 422
    assert "A note needs some text" in response.text
    assert "form" in response.text  # the composer is re-rendered, not a JSON body


def test_search_targets_the_grid_and_includes_the_query(client, web_service):
    make(web_service, body="BLÅ")
    make(web_service, body="other")
    html = client.get("/notes", params={"q": "blå"}).text
    assert "BLÅ" in html and "other" not in html


def test_delete_moves_to_trash_and_updates_the_count_out_of_band(client, web_service):
    note = make(web_service, body="bye")
    response = client.post(f"/notes/{note.id}/delete")
    assert response.status_code == 200
    assert "bye" not in response.text
    assert 'id="trashCount"' in response.text and ">1<" in response.text
    assert web_service.count_trash() == 1


def test_a_foreign_origin_is_refused_and_our_own_passes(client):
    refused = client.post("/notes", data={"body": "x", "author_type": "human"},
                          headers={"Origin": "http://evil.example"})
    assert refused.status_code == 403
    allowed = client.post("/notes", data={"body": "x", "author_type": "human"},
                          headers={"Origin": "http://testserver"})
    assert allowed.status_code == 200


def test_a_bad_ref_is_an_html_error(client):
    response = client.post("/notes/zz/delete")
    assert response.status_code == 400
    assert "An id is 3 to 6 characters" in response.text


def test_a_note_created_by_an_agent_is_visible_to_the_web_board(client, web_service):
    web_service.create_note(NoteCreate(body="from an agent", author_type="agent"), actor="mcp:agent")
    assert "from an agent" in client.get("/notes").text
