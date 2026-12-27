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
    assert "No whispers yet. Write one above, or connect an agent to" in response.text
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
    assert "A whisper needs a title or some text" in response.text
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
    assert "This whisper changed while you were editing" in response.text
    assert "my draft" in response.text and "agent change" in response.text
    assert 'name="expected_version" value="2"' in response.text
    again = client.post(f"/notes/{note.id}", data={
        "expected_version": "2", "title": "", "body": "my draft", "color": "default"})
    assert again.status_code == 200
    assert web_service.get_note(note.id).body == "my draft"


def test_editing_a_trashed_note_explains_the_trash(client, web_service):
    note = make(web_service, body="b")
    web_service.delete_note(note.id, actor="web", by="human")
    response = client.post(f"/notes/{note.id}", data={
        "expected_version": "1", "title": "", "body": "x", "color": "default"})
    assert response.status_code == 400
    assert "That whisper is in the trash. Restore it first." in response.text


def test_a_missing_note_is_404(client):
    response = client.get("/notes/999999/edit")
    assert response.status_code == 404
    assert "No whisper with that id." in response.text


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
    web_service.delete_note(note.id, actor="web", by="human")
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
    web_service.delete_note(note.id, actor="web", by="human")
    response = client.post(f"/trash/{note.id}/restore")
    assert response.status_code == 200
    assert "The trash is empty." in response.text
    assert 'id="trashCount"' in response.text and ">0<" in response.text
    assert [n.id for n in web_service.list_notes()] == [note.id]


def test_purge_deletes_forever(client, web_service):
    note = make(web_service, body="forever gone")
    web_service.delete_note(note.id, actor="web", by="human")
    response = client.post(f"/trash/{note.id}/purge")
    assert response.status_code == 200
    assert "The trash is empty." in response.text
    with pytest.raises(NoteNotFound):
        web_service.get_note(note.id)


def test_restoring_an_unknown_note_reports_it_in_the_trash(client):
    response = client.post("/trash/999999/restore")
    assert response.status_code == 404
    assert "No whisper with that id." in response.text


def test_purging_a_live_note_reports_it_is_not_in_the_trash(client, web_service):
    note = make(web_service, body="still here")
    response = client.post(f"/trash/{note.id}/purge")
    assert response.status_code == 400
    assert "That whisper is not in the trash." in response.text


def test_empty_trash_removes_everything(client, web_service):
    first = make(web_service, body="a")
    second = make(web_service, body="b")
    web_service.delete_note(first.id, actor="web", by="human")
    web_service.delete_note(second.id, actor="web", by="human")
    response = client.post("/trash/empty")
    assert response.status_code == 200
    assert web_service.count_trash() == 0
    assert "The trash is empty." in response.text


import re


def fingerprint(html):
    return re.search(r'hx-get="/notes\?q=[^"&]*&amp;fp=([0-9a-f]+)"', html).group(1)


def test_dialog_triggers_swap_into_the_dialog_not_over_it(client, web_service):
    # #boardRegion carries hx-swap="outerHTML", which htmx children inherit. A trigger
    # aimed at #dialogBody must say innerHTML or it replaces the dialog body itself.
    note = make(web_service, body="b")
    html = client.get("/").text
    for trigger in re.findall(r'<button[^>]*hx-target="#dialogBody"[^>]*>', html):
        assert 'hx-swap="innerHTML"' in trigger, trigger
    view = client.get(f"/notes/{note.id}").text
    for trigger in re.findall(r'<button[^>]*hx-target="#dialogBody"[^>]*>', view):
        assert 'hx-swap="innerHTML"' in trigger, trigger


def test_every_retarget_to_the_dialog_also_reswaps(client, web_service):
    note = make(web_service, body="original")
    invalid = client.post(f"/notes/{note.id}", data={"body": "x"})
    web_service.update_note(note.id, NoteUpdate(expected_version=1, body="agent"), actor="mcp:agent")
    conflict = client.post(f"/notes/{note.id}", data={"expected_version": "1", "body": "mine"})
    web_service.delete_note(note.id, actor="web", by="human")
    trashed = client.post(f"/notes/{note.id}", data={"expected_version": "2", "body": "mine"})
    missing = client.get("/notes/999999/edit")
    for response in (invalid, conflict, trashed, missing):
        assert response.headers["HX-Retarget"] == "#dialogBody"
        assert response.headers["HX-Reswap"] == "innerHTML"


def test_a_save_that_changes_nothing_keeps_the_version(client, web_service):
    note = make(web_service, title="T", body="B", color="blue")
    client.post(f"/notes/{note.id}", data={"expected_version": "1", "title": "T", "body": "B",
                                           "color": "blue"})
    assert web_service.get_note(note.id).version == 1


def test_saving_deleting_and_adding_keep_the_search(client, web_service):
    alpha = make(web_service, body="alpha note")
    beta = make(web_service, body="beta note")
    saved = client.post(f"/notes/{alpha.id}", data={"expected_version": "1", "body": "alpha 2",
                                                    "q": "alpha"}).text
    assert "alpha 2" in saved and "beta note" not in saved
    assert 'hx-get="/notes?q=alpha&amp;fp=' in saved
    added = client.post("/notes", data={"body": "gamma", "q": "alpha"}).text
    assert "alpha 2" in added and "beta note" not in added and 'value="alpha"' not in added
    deleted = client.post(f"/notes/{beta.id}/delete", data={"q": "beta"}).text
    assert "No matches for" in deleted


def test_a_note_trashed_while_editing_keeps_the_draft(client, web_service):
    note = make(web_service, body="b")
    web_service.delete_note(note.id, actor="web", by="human")
    response = client.post(f"/notes/{note.id}", data={"expected_version": "1", "body": "my draft"})
    assert response.status_code == 400
    assert "That whisper is in the trash. Restore it first." in response.text
    assert "my draft" in response.text and 'id="edit-body"' in response.text


def test_a_note_purged_while_editing_keeps_the_draft(client, web_service):
    response = client.post("/notes/999999", data={"expected_version": "1", "body": "my draft"})
    assert response.status_code == 404
    assert "No whisper with that id." in response.text
    assert "my draft" in response.text
    assert "hx-post" not in response.text  # nothing to save to; the text is there to copy


def test_the_poll_answers_204_while_nothing_changed(client, web_service, clock):
    note = make(web_service, body="b")
    fp = fingerprint(client.get("/").text)
    assert client.get("/notes", params={"q": "", "fp": fp}).status_code == 204
    clock.advance(minutes=2)  # "just now" becomes "2 minutes ago"
    moved = client.get("/notes", params={"q": "", "fp": fp})
    assert moved.status_code == 200
    fp = fingerprint(moved.text)
    web_service.delete_note(note.id, actor="web", by="human")
    assert client.get("/notes", params={"q": "", "fp": fp}).status_code == 200


def test_the_poll_refreshes_the_trash_count(client, web_service):
    note = make(web_service, body="b")
    web_service.delete_note(note.id, actor="web", by="human")
    html = client.get("/notes").text
    assert '<span id="trashCount" hx-swap-oob="true">1</span>' in html


def test_the_board_page_has_one_trash_count(client):
    assert client.get("/").text.count('id="trashCount"') == 1


def test_the_web_always_creates_human_notes(client, web_service):
    client.post("/notes", data={"body": "x", "author_type": "agent", "author_name": "spoof"})
    note = web_service.list_notes()[0]
    assert note.author_type.value == "human" and note.author_name is None


def test_a_leading_newline_survives_the_edit_dialog(client, web_service):
    # HTML drops one newline right after <textarea>, so the template must add its own.
    note = make(web_service, body="\nsecond line")
    html = client.get(f"/notes/{note.id}/edit").text
    assert re.search(r'<textarea[^>]*id="edit-body"[^>]*>\n\nsecond line</textarea>', html)


def test_a_whisper_without_a_title_shows_only_its_text(client, web_service):
    note = make(web_service, body="Hello\nworld")
    opener = r'class="note-open note-open--bare"[^>]*>\s*Open whisper\s*</button>'
    board = client.get("/").text
    assert 'class="note-title"' not in board and re.search(opener, board)
    view = client.get(f"/notes/{note.id}").text
    assert re.search(r'<h2 class="visually-hidden" id="dialogTitle">Whisper</h2>', view)
    conflict = client.post(f"/notes/{note.id}", data={"expected_version": "9", "title": "",
                                                      "body": "draft", "color": "default"}).text
    assert "Latest version" in conflict and 'class="latest-title"' not in conflict
    client.post(f"/notes/{note.id}/delete")
    trash = client.get("/trash").text
    assert 'class="note-title"' not in trash and re.search(opener, trash)


def test_links_open_in_a_new_tab(client, web_service):
    note = make(web_service, body="see https://example.org/x")
    link = '<a href="https://example.org/x" rel="noopener" target="_blank">'
    assert link in client.get("/").text
    assert link in client.get(f"/notes/{note.id}").text
    client.post(f"/notes/{note.id}/delete")
    assert link in client.get("/trash").text


def test_the_composer_names_its_fields_without_visible_labels(client):
    html = client.get("/").text
    assert "New whisper</h2>" in html and "Add whisper</button>" in html
    assert '<label class="visually-hidden" for="note-title">Title</label>' in html
    assert '<label class="visually-hidden" for="note-body">Text</label>' in html
    assert 'placeholder="Write a whisper (for yourself or for the agents)"' in html


def test_the_page_says_whisper_not_note(client, web_service):
    note = make(web_service, title="T", body="b")
    gone = make(web_service, title="G", body="b")
    client.post(f"/notes/{gone.id}/delete")
    for path in ("/", "/trash", f"/notes/{note.id}", f"/notes/{note.id}/edit", "/?q=none"):
        html = client.get(path).text
        words = " ".join(re.findall(r">([^<]+)<", html) + re.findall(
            r'(?:aria-label|placeholder|title|hx-confirm|data-confirm-\w+)="([^"]*)"', html))
        assert not re.search(r"\bnotes?\b", words, re.IGNORECASE), (path, words)


def test_the_view_dialog_shows_the_whole_note(client, web_service):
    body = "\n".join(f"line {i}" for i in range(30))
    note = make(web_service, body=body, title="Long")
    html = client.get(f"/notes/{note.id}").text
    assert 'id="dialogTitle"' in html and "line 29" in html
    assert f'hx-get="/notes/{note.id}/edit"' in html
    web_service.delete_note(note.id, actor="web", by="human")
    trashed = client.get(f"/notes/{note.id}").text
    assert "line 29" in trashed and "/edit" not in trashed
    assert client.get("/notes/999999").status_code == 404


def test_the_empty_trash_button_follows_the_count(client, web_service):
    note = make(web_service, body="b")
    web_service.delete_note(note.id, actor="web", by="human")
    page = client.get("/trash").text
    assert re.search(r'<button id="emptyTrash"(?![^>]*disabled)[^>]*>', page)
    emptied = client.post("/trash/empty").text
    assert re.search(r'<button id="emptyTrash"[^>]*hx-swap-oob="true"[^>]*disabled', emptied)


def test_the_colour_group_is_labelled_by_its_own_heading(client, web_service):
    note = make(web_service, body="b")
    assert 'aria-labelledby="composer-colour"' in client.get("/").text
    assert 'aria-labelledby="edit-colour"' in client.get(f"/notes/{note.id}/edit").text


def test_an_unknown_host_is_refused_everywhere(client):
    for method, path in (("get", "/"), ("get", "/health"), ("post", "/mcp")):
        response = getattr(client, method)(path, headers={"Host": "evil.example:8007"})
        assert response.status_code == 400, path
    assert client.get("/health", headers={"Host": "127.0.0.1:8000"}).status_code == 200
    assert client.get("/health", headers={"Host": "[::1]:8000"}).status_code == 200
    assert client.get("/health", headers={"Host": "localhost"}).status_code == 200


def test_the_board_shows_the_activity_chart(client, web_service):
    make(web_service)
    html = client.get("/").text
    assert 'id="activity"' in html
    assert "Activity, last 30 days" in html
    assert "Created <b>1</b>" in html and "Deleted <b>0</b>" in html
    assert 'hx-swap-oob' not in html.split('id="activity"')[0].rsplit("<", 1)[-1]


def test_the_poll_redraws_the_chart_after_a_change(client, web_service):
    fp = fingerprint(client.get("/").text)
    assert client.get("/notes", params={"q": "", "fp": fp}).status_code == 204
    make(web_service, author_type="agent")
    moved = client.get("/notes", params={"q": "", "fp": fp})
    assert moved.status_code == 200
    assert re.search(r'<figure[^>]*id="activity"[^>]*hx-swap-oob="true"', moved.text)
    assert "Created <b>1</b>" in moved.text


def test_the_chart_ignores_the_search(client, web_service):
    make(web_service, body="one")
    make(web_service, body="two")
    html = client.get("/notes", params={"q": "zzz"}).text
    assert "Created <b>2</b>" in html


def test_the_trash_page_has_no_chart(client):
    assert 'id="activity"' not in client.get("/trash").text


def test_an_emptied_edit_keeps_the_dialog_usable(client, web_service):
    note = make(web_service, title="T", body="B")
    response = client.post(f"/notes/{note.id}", data={"expected_version": "1", "title": "",
                                                      "body": "  ", "color": "blue"})
    assert response.status_code == 422
    assert "A whisper needs a title or some text." in response.text
    assert f'hx-post="/notes/{note.id}"' in response.text
    assert 'name="expected_version" value="1"' in response.text
    assert "disabled" not in response.text
    assert web_service.get_note(note.id) == note


def test_a_title_only_note_has_no_empty_text_area(client, web_service):
    note = make(web_service, title="Only a title", body="")
    board = client.get("/").text
    assert "Only a title" in board and 'class="note-body"' not in board
    assert 'class="view-body"' not in client.get(f"/notes/{note.id}").text
    client.post(f"/notes/{note.id}/delete")
    trash = client.get("/trash").text
    assert "Only a title" in trash and 'class="note-body"' not in trash


def test_a_conflict_with_a_title_only_version_shows_no_empty_text(client, web_service):
    note = make(web_service, title="Now only a title", body="")
    response = client.post(f"/notes/{note.id}", data={"expected_version": "9", "title": "T",
                                                      "body": "draft", "color": "default"})
    assert "Latest version" in response.text and 'class="latest-body"' not in response.text


def test_copy_holds_the_title_and_the_text(client, web_service):
    both = make(web_service, title="T", body='say "hi"\n<b>')
    title = make(web_service, title="Only title", body="")
    text = make(web_service, body="only text")
    board = client.get("/").text
    for note, copied in ((both, "T\n\nsay &#34;hi&#34;\n&lt;b&gt;"), (title, "Only title"),
                         (text, "only text")):
        attribute = f'data-copy="{copied}"'
        assert attribute in board
        view = client.get(f"/notes/{note.id}").text
        assert attribute in view and "Copy whisper" in view
    assert board.count('aria-label="Copy whisper"') == 3
    client.post(f"/notes/{both.id}/delete")
    assert "Copy whisper" in client.get(f"/notes/{both.id}").text
