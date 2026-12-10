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


from whisper.errors import NoteNotFound
from whisper.schemas import NoteUpdate


def test_the_edit_dialog_renders_the_current_values_and_version(client, web_service):
    note = make(web_service, title="Title", body="Body", color="blue")
    html = client.get(f"/notes/{note.id}/edit").text
    assert f'hx-post="/notes/{note.id}"' in html
    assert "Title" in html and "Body" in html
    assert 'name="expected_version" value="1"' in html
    assert 'value="blue"' in html and "checked" in html


def test_a_save_updates_the_note_and_closes_the_dialog(client, web_service):
    note = make(web_service, body="old")
    response = client.post(f"/notes/{note.id}", data={
        "expected_version": "1", "title": "New", "body": "new body", "color": "green"})
    assert response.status_code == 200
    assert "new body" in response.text
    assert response.headers["HX-Trigger-After-Swap"] == '{"closeDialog": true}'
    updated = web_service.get_note(note.id)
    assert (updated.title, updated.body, updated.version) == ("New", "new body", 2)


def test_a_conflict_keeps_the_draft_and_shows_the_latest(client, web_service):
    note = make(web_service, body="original")
    web_service.update_note(note.id, NoteUpdate(expected_version=1, body="agent change"),
                            actor="mcp:agent")
    response = client.post(f"/notes/{note.id}", data={
        "expected_version": "1", "title": "", "body": "my draft", "color": "default"})
    assert response.status_code == 200
    assert "This note changed while you were editing" in response.text
    assert "my draft" in response.text and "agent change" in response.text
    assert 'name="expected_version" value="2"' in response.text
    again = client.post(f"/notes/{note.id}", data={
        "expected_version": "2", "title": "", "body": "my draft", "color": "default"})
    assert again.status_code == 200
    assert web_service.get_note(note.id).body == "my draft"


def test_editing_a_trashed_note_explains_the_trash(client, web_service):
    note = make(web_service, body="b")
    web_service.delete_note(note.id, actor="web")
    response = client.post(f"/notes/{note.id}", data={
        "expected_version": "1", "title": "", "body": "x", "color": "default"})
    assert response.status_code == 400
    assert "That note is in the trash. Restore it first." in response.text


def test_a_missing_note_is_404(client):
    response = client.get("/notes/999999/edit")
    assert response.status_code == 404
    assert "No note with that id." in response.text


def test_a_bad_ref_on_save_is_a_dialog_error(client):
    response = client.post("/notes/zz", data={"expected_version": "1", "body": "x"})
    assert response.status_code == 400
    assert "An id is 3 to 6 characters" in response.text


def test_a_missing_expected_version_reopens_the_dialog(client, web_service):
    note = make(web_service, body="original")
    response = client.post(f"/notes/{note.id}",
                           data={"title": "", "body": "my draft", "color": "default"})
    assert response.status_code == 422
    assert response.headers["HX-Retarget"] == "#dialogBody"
    assert 'id="dialogTitle"' in response.text and "my draft" in response.text
    assert "valid integer" in response.text


def test_urls_in_a_body_are_linkified(client, web_service):
    make(web_service, body="see https://example.com/x for details")
    html = client.get("/").text
    assert '<a href="https://example.com/x"' in html
    assert 'rel="noopener"' in html


def test_the_trash_page_shows_deleted_and_purge_times(client, web_service, clock):
    note = make(web_service, body="gone")
    web_service.delete_note(note.id, actor="web")
    clock.advance(hours=2)
    html = client.get("/trash").text
    assert "Deleted 2 hours ago" in html
    assert "purges in 46 hours" in html
    assert note.id in html


def test_the_trash_page_is_empty_without_trash(client):
    response = client.get("/trash")
    assert response.status_code == 200
    assert "The trash is empty." in response.text
    assert 'href="/"' in response.text


def test_restore_returns_the_note_to_the_board(client, web_service):
    note = make(web_service, body="back soon")
    web_service.delete_note(note.id, actor="web")
    response = client.post(f"/trash/{note.id}/restore")
    assert response.status_code == 200
    assert "The trash is empty." in response.text
    assert 'id="trashCount"' in response.text and ">0<" in response.text
    assert [n.id for n in web_service.list_notes()] == [note.id]


def test_purge_deletes_forever(client, web_service):
    note = make(web_service, body="forever gone")
    web_service.delete_note(note.id, actor="web")
    response = client.post(f"/trash/{note.id}/purge")
    assert response.status_code == 200
    assert "The trash is empty." in response.text
    with pytest.raises(NoteNotFound):
        web_service.get_note(note.id)


def test_restoring_an_unknown_note_reports_it_in_the_trash(client):
    response = client.post("/trash/999999/restore")
    assert response.status_code == 404
    assert "No note with that id." in response.text


def test_purging_a_live_note_reports_it_is_not_in_the_trash(client, web_service):
    note = make(web_service, body="still here")
    response = client.post(f"/trash/{note.id}/purge")
    assert response.status_code == 400
    assert "That note is not in the trash." in response.text


def test_empty_trash_removes_everything(client, web_service):
    first = make(web_service, body="a")
    second = make(web_service, body="b")
    web_service.delete_note(first.id, actor="web")
    web_service.delete_note(second.id, actor="web")
    response = client.post("/trash/empty")
    assert response.status_code == 200
    assert web_service.count_trash() == 0
    assert "The trash is empty." in response.text
