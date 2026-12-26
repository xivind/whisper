"""The board in a real browser: htmx swaps, the dialog, the poll and the search.

TestClient cannot see what htmx does with a response (attribute inheritance, retargets,
swap styles), so these tests drive Chromium against a live server. They need the
`browser` dependency group and a system Chromium, and skip without them:

    uv run --group browser pytest tests/test_browser.py

Set WHISPER_CHROMIUM to the browser's path if it is not on PATH as chromium.
"""

import os
import re
import shutil
import socket
import threading
import time

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

CHROMIUM = os.environ.get("WHISPER_CHROMIUM") or next(
    (path for name in ("chromium", "chromium-browser", "google-chrome")
     if (path := shutil.which(name))), None)
if CHROMIUM is None:
    pytest.skip("no Chromium found; set WHISPER_CHROMIUM", allow_module_level=True)


@pytest.fixture
def server(tmp_path):
    import uvicorn

    from whisper.main import create_app
    from whisper.settings import Settings

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    app = create_app(Settings(db_path=tmp_path / "whisper.db"), start_purge=False)
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not srv.started:
        assert time.monotonic() < deadline, "server did not start"
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}", app.state.service
    srv.should_exit = True
    thread.join(timeout=10)


@pytest.fixture
def page():
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROMIUM, args=["--no-sandbox"])
        tab = browser.new_page()
        errors = []
        # Confirmations use the page's own dialog; a native one is a failure.
        tab.on("dialog", lambda d: (errors.append(f"native dialog: {d.message}"), d.dismiss()))
        tab.on("console", lambda m: errors.append(m.text) if "htmx" in m.text else None)
        yield tab
        browser.close()
        assert not errors, errors


def note(service, body="first body", **values):
    from whisper.schemas import NoteCreate

    return service.create_note(NoteCreate(body=body, author_type="agent", **values),
                               actor="mcp:agent")


def dialog_open(page):
    return page.evaluate("document.getElementById('dialog').open")


def test_edit_survives_a_conflict_and_works_again(server, page):
    from whisper.schemas import NoteUpdate

    base, service = server
    n = note(service, title="Alpha")
    page.goto(base)
    page.click('button[aria-label="Edit note"]')
    page.wait_for_selector("dialog[open] #edit-body")
    page.fill("#edit-body", "human draft")
    service.update_note(n.id, NoteUpdate(expected_version=1, body="agent change"),
                        actor="mcp:agent")
    page.click("dialog button[type=submit]")
    page.wait_for_selector("dialog .conflict")
    assert page.locator("#dialogBody").count() == 1
    assert page.input_value("#edit-body") == "human draft"
    assert "agent change" in page.inner_text("dialog .latest-body")
    page.click("dialog button[type=submit]")  # the deliberate overwrite
    page.wait_for_function("!document.getElementById('dialog').open")
    assert service.get_note(n.id).body == "human draft"
    page.click('button[aria-label="Edit note"]')
    page.wait_for_selector("dialog[open] #edit-body")
    assert page.input_value("#edit-body") == "human draft"


def test_the_title_opens_the_whole_note_and_leads_to_edit(server, page):
    base, service = server
    note(service, body="\n".join(f"line {i}" for i in range(30)), title="Long")
    page.goto(base)
    page.click(".note-open")
    page.wait_for_selector("dialog[open] .view-body")
    assert "line 29" in page.inner_text(".view-body")
    page.click("dialog >> text=Edit")
    page.wait_for_selector("dialog[open] #edit-body")
    assert dialog_open(page)


def test_the_poll_keeps_the_selection_while_nothing_changes(server, page):
    base, service = server
    note(service)
    page.goto(base)
    page.evaluate("""() => { const r = document.createRange();
        r.selectNodeContents(document.querySelector('.note-body'));
        getSelection().removeAllRanges(); getSelection().addRange(r); }""")
    with page.expect_response(lambda r: "/notes?" in r.url and r.status == 204, timeout=8000):
        pass
    assert page.evaluate("getSelection().toString()") == "first body"


def test_the_poll_shows_an_agent_note(server, page):
    base, service = server
    page.goto(base)
    note(service, body="from an agent")
    page.wait_for_selector("text=from an agent", timeout=8000)


def test_a_save_during_a_search_keeps_the_filter(server, page):
    base, service = server
    note(service, body="alpha note")
    note(service, body="beta note")
    page.goto(base)
    page.fill("#search", "beta")
    page.wait_for_function("document.querySelectorAll('.note-card').length === 1")
    page.click('button[aria-label="Edit note"]')
    page.wait_for_selector("dialog[open] #edit-body")
    page.fill("#edit-body", "beta edited")
    page.click("dialog button[type=submit]")
    page.wait_for_selector("text=beta edited")
    assert page.locator(".note-card").count() == 1
    assert re.search(r"q=beta", page.get_attribute("#boardRegion", "hx-get"))


def test_delete_restore_and_the_trash_controls(server, page):
    base, service = server
    note(service, body="to the trash")
    page.goto(base)
    page.click('button[aria-label="Delete note"]')
    page.click("#confirmDialog[open] #confirmButton")
    page.wait_for_function("document.getElementById('trashCount').textContent.trim() === '1'")
    page.goto(base + "/trash")
    assert page.is_enabled("#emptyTrash")
    page.click("text=Restore")
    page.wait_for_selector("text=The trash is empty.")
    assert page.is_disabled("#emptyTrash")
    assert page.inner_text("#trashCount").strip() == "0"


def test_delete_asks_in_the_page_dialog_and_cancel_keeps_the_note(server, page):
    base, service = server
    n = note(service, body="keep me")
    page.goto(base)
    page.click('button[aria-label="Delete note"]')
    page.wait_for_selector("#confirmDialog[open]")
    assert page.inner_text("#confirmTitle") == "Move this note to the trash?"
    assert page.inner_text("#confirmButton").strip() == "Move to trash"
    page.click("#confirmDialog >> text=Cancel")
    assert not page.evaluate("document.getElementById('confirmDialog').open")
    page.click('button[aria-label="Delete note"]')
    page.wait_for_selector("#confirmDialog[open]")
    page.keyboard.press("Escape")
    assert not page.evaluate("document.getElementById('confirmDialog').open")
    page.wait_for_timeout(300)
    assert service.get_note(n.id).deleted_at is None
    assert page.inner_text("#trashCount").strip() == "0"


def test_delete_forever_and_empty_trash_confirm_in_the_page_dialog(server, page):
    base, service = server
    for body in ("one", "two"):
        service.delete_note(note(service, body=body).id, actor="web", by="human")
    page.goto(base + "/trash")
    page.locator("text=Delete forever").first.click()
    page.wait_for_selector("#confirmDialog[open]")
    assert "cannot be undone" in page.inner_text("#confirmDetail")
    assert page.inner_text("#confirmButton").strip() == "Delete forever"
    page.click("#confirmButton")
    page.wait_for_function("document.querySelectorAll('.trash-card').length === 1")
    page.click("#emptyTrash")
    page.wait_for_selector("#confirmDialog[open]")
    assert page.inner_text("#confirmButton").strip() == "Empty trash"
    page.click("#confirmButton")
    page.wait_for_selector("text=The trash is empty.")


def test_danger_buttons_keep_dark_red_text_on_hover_and_press(server, page):
    base, service = server
    service.delete_note(note(service).id, actor="web", by="human")
    page.goto(base + "/trash")
    colours = "e => { const c = getComputedStyle(e); return [c.color, c.borderColor]; }"
    error_text = "rgb(153, 27, 27)"
    for selector in (".trash-card .btn-danger", "#emptyTrash"):
        page.hover(selector)
        page.wait_for_timeout(200)  # Bootstrap's transition
        assert page.eval_on_selector(selector, colours) == [error_text, error_text]
        page.mouse.down()  # pressed, :active
        page.wait_for_timeout(200)
        assert page.eval_on_selector(selector, colours) == [error_text, error_text]
        page.mouse.move(0, 0)  # release away from the button, so nothing is clicked
        page.mouse.up()


def test_a_long_author_badge_wraps_inside_the_card(server, page):
    base, service = server
    note(service, author_name="Claude (reviewer, Les Causeurs) on the long branch")
    page.set_viewport_size({"width": 1300, "height": 900})  # four narrow columns
    page.goto(base)
    edges = """() => {
      const card = document.querySelector('.note-card').getBoundingClientRect();
      const badge = document.querySelector('.badge-author').getBoundingClientRect();
      return [badge.right, card.right];
    }"""
    badge_right, card_right = page.evaluate(edges)
    assert badge_right <= card_right


def boxes(page):
    return page.evaluate("""() => {
      const r = s => document.querySelector(s).getBoundingClientRect();
      const t = r('.page-title').top, s = r('.page-sub');
      return {title: {top: t, bottom: s.bottom, right: Math.max(r('.page-title').right, s.right)},
              chart: r('#activity'), width: document.documentElement.clientWidth};
    }""")


def test_the_chart_sits_beside_the_title_on_desktop(server, page):
    base, service = server
    note(service)
    page.set_viewport_size({"width": 1300, "height": 900})
    page.goto(base)
    b = boxes(page)
    title, chart = b["title"], b["chart"]
    assert chart["left"] > title["right"]
    assert chart["top"] < title["bottom"]
    title_mid = (title["top"] + title["bottom"]) / 2
    chart_mid = chart["top"] + chart["height"] / 2
    assert abs(title_mid - chart_mid) <= 2
    assert chart["right"] <= b["width"]


def test_the_chart_moves_below_the_title_on_a_phone(server, page):
    base, service = server
    note(service)
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(base)
    b = boxes(page)
    assert b["chart"]["top"] >= b["title"]["bottom"]
    assert b["chart"]["right"] <= b["width"]


def test_the_composer_accepts_only_a_title(server, page):
    base, service = server
    page.goto(base)
    page.fill("#note-title", "Only a title")
    page.click(".composer button[type=submit]")
    page.wait_for_selector(".note-open >> text=Only a title")
    assert service.list_notes()[0].body == ""


def note_requests(page):
    """The paths the page asks for from now on; opening a note asks for /notes/<id>."""
    paths = []
    page.on("request", lambda r: paths.append(re.sub(r"^https?://[^/]+", "", r.url)))
    return paths


def test_clicking_the_text_opens_the_note(server, page):
    base, service = server
    n = note(service, title="Alpha", body="some words")
    page.goto(base)
    page.click(".note-body")
    page.wait_for_selector("dialog[open] .view-body")
    assert page.inner_text("#dialogTitle") == "Alpha"
    service.delete_note(n.id, actor="mcp:agent", by="agent")
    page.goto(base + "/trash")
    page.click(".note-body")
    page.wait_for_selector("dialog[open] .view-body")


def test_a_link_in_the_text_does_not_open_the_note(server, page):
    base, service = server
    n = note(service, body=f"{base}/health")
    page.goto(base)
    # 204 keeps the browser on the board, so an opened dialog would show.
    page.route("**/health", lambda route: route.fulfill(status=204))
    paths = note_requests(page)
    page.click(".note-body a")
    page.wait_for_timeout(500)
    assert "/health" in paths
    assert f"/notes/{n.id}" not in paths
    assert not dialog_open(page)


def test_selecting_text_does_not_open_the_note(server, page):
    base, service = server
    n = note(service, body="several words to drag across")
    page.set_viewport_size({"width": 1280, "height": 1200})  # nothing scrolls under the drag
    page.goto(base)
    paths = note_requests(page)
    box = page.locator(".note-body").bounding_box()
    y = box["y"] + 11
    page.mouse.move(box["x"] + 5, y)
    page.mouse.down()
    page.mouse.move(box["x"] + 60, y, steps=5)
    page.mouse.move(box["x"] + 120, y, steps=5)
    page.mouse.up()
    page.wait_for_timeout(500)
    selected = page.evaluate("getSelection().toString()")
    assert selected and selected in "several words to drag across"
    assert f"/notes/{n.id}" not in paths
    assert not dialog_open(page)


@pytest.mark.parametrize("clipboard", ["modern", "fallback"])
def test_copy_text_copies_the_exact_text(server, page, clipboard):
    base, service = server
    body = '\n  "quoted" <b>&amp;</b>\n\nlast'
    note(service, title="Alpha", body=body)
    page.context.grant_permissions(["clipboard-read", "clipboard-write"], origin=base)
    page.goto(base)
    page.evaluate("""async () => {
        window.readBack = navigator.clipboard.readText.bind(navigator.clipboard);
        await navigator.clipboard.writeText("before");
    }""")
    if clipboard == "fallback":  # plain http on the LAN has no navigator.clipboard
        page.evaluate("Object.defineProperty(navigator, 'clipboard', {value: undefined})")
    page.click(".note-open")
    page.click("dialog[open] >> text=Copy text")
    page.wait_for_selector("#messageToast >> text=Text copied.", state="visible")
    assert page.evaluate("window.readBack()") == body


@pytest.mark.parametrize("width", [360, 320])
def test_the_read_dialog_buttons_fit_a_small_phone(server, page, width):
    base, service = server
    note(service, title="Alpha")
    page.set_viewport_size({"width": width, "height": 700})
    page.goto(base)
    page.click(".note-open")
    page.wait_for_selector("dialog[open] >> text=Copy text")
    boxes = page.evaluate("""() => {
        const outer = document.getElementById("dialog").getBoundingClientRect();
        return [...document.querySelectorAll("#dialogBody .dlg-foot .btn")].map((b) => {
            const r = b.getBoundingClientRect();
            const range = document.createRange();
            range.selectNodeContents(b.lastChild);
            const lines = [...range.getClientRects()].filter((line) => line.width > 1).length;
            return {inside: r.left >= outer.left && r.right <= outer.right, lines};
        });
    }""")
    assert len(boxes) == 3
    assert all(box["inside"] and box["lines"] == 1 for box in boxes), boxes


def toast_open(page):
    return page.evaluate("document.getElementById('messageToast').matches(':popover-open')")


def test_the_toast_can_be_closed_over_an_open_dialog(server, page):
    base, service = server
    page.set_default_timeout(5000)
    note(service, title="Alpha")
    page.goto(base)
    page.click(".note-open")
    page.click("dialog[open] >> text=Copy text")
    page.click("[data-close-toast]")
    assert not toast_open(page)
    assert dialog_open(page)


def test_a_toast_outlives_the_dialog_it_was_shown_over(server, page):
    base, service = server
    page.set_default_timeout(5000)
    note(service, title="Alpha")
    page.goto(base)
    page.click(".note-open")
    page.click("dialog[open] >> text=Copy text")
    page.wait_for_selector("#messageToast >> text=Text copied.", state="visible")
    page.click("dialog[open] .dlg-foot >> text=Close")
    page.wait_for_timeout(300)
    assert not dialog_open(page)
    assert page.locator("#messageToast").is_visible()
    page.click("[data-close-toast]")
    assert not toast_open(page)


def test_the_toast_leaves_the_dialog_buttons_free_on_a_phone(server, page):
    base, service = server
    page.set_default_timeout(5000)
    note(service, title="Alpha", body="\n".join(f"line {i}" for i in range(60)))
    page.set_viewport_size({"width": 375, "height": 667})
    page.goto(base)
    page.click(".note-open")
    page.click("dialog[open] >> text=Copy text")
    page.wait_for_selector("#messageToast >> text=Text copied.", state="visible")
    toast = page.locator("#messageToast").bounding_box()
    foot = page.locator("dialog[open] .dlg-foot").bounding_box()
    assert toast["y"] + toast["height"] <= foot["y"]


def test_copying_without_a_clipboard_keeps_the_keyboard_focus(server, page):
    base, service = server
    page.set_default_timeout(5000)
    note(service, title="Alpha")
    page.goto(base)
    page.evaluate("Object.defineProperty(navigator, 'clipboard', {value: undefined})")
    page.click(".note-open")
    page.locator("dialog[open] button:has-text('Copy text')").focus()
    page.keyboard.press("Enter")
    page.wait_for_selector("#messageToast >> text=Text copied.", state="visible")
    assert page.evaluate("document.activeElement.matches('button[data-copy]')")


def test_the_edit_dialog_can_clear_the_text(server, page):
    base, service = server
    page.set_default_timeout(5000)
    n = note(service, title="Alpha")
    page.goto(base)
    page.click('button[aria-label="Edit note"]')
    page.fill("dialog[open] #edit-body", "")
    page.click("dialog button[type=submit]")
    page.wait_for_function("!document.getElementById('dialog').open")
    assert service.get_note(n.id).body == ""
