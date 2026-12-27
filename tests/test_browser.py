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
    page.click('button[aria-label="Edit whisper"]')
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
    page.click('button[aria-label="Edit whisper"]')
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
    page.click('button[aria-label="Edit whisper"]')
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
    page.click('button[aria-label="Delete whisper"]')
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
    page.click('button[aria-label="Delete whisper"]')
    page.wait_for_selector("#confirmDialog[open]")
    assert page.inner_text("#confirmTitle") == "Move this whisper to the trash?"
    assert page.inner_text("#confirmButton").strip() == "Move to trash"
    page.click("#confirmDialog >> text=Cancel")
    assert not page.evaluate("document.getElementById('confirmDialog').open")
    page.click('button[aria-label="Delete whisper"]')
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


def test_a_link_in_the_text_opens_a_new_tab_and_not_the_note(server, page):
    base, service = server
    n = note(service, body=f"{base}/health")
    page.goto(base)
    paths = note_requests(page)
    with page.expect_popup() as popup:
        page.click(".note-body a")
    assert popup.value.url == f"{base}/health"
    page.wait_for_timeout(500)
    assert page.url.rstrip("/") == base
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
    page.click("dialog[open] >> text=Copy whisper")
    page.wait_for_selector("#messageToast >> text=Whisper copied.", state="visible")
    assert page.evaluate("window.readBack()") == "Alpha\n\n" + body


@pytest.mark.parametrize("width", [360, 320])
def test_the_read_dialog_buttons_fit_a_small_phone(server, page, width):
    base, service = server
    note(service, title="Alpha")
    page.set_viewport_size({"width": width, "height": 700})
    page.goto(base)
    page.click(".note-open")
    page.wait_for_selector("dialog[open] >> text=Copy whisper")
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
    page.click("dialog[open] >> text=Copy whisper")
    page.click("[data-close-toast]")
    assert not toast_open(page)
    assert dialog_open(page)


def test_a_toast_outlives_the_dialog_it_was_shown_over(server, page):
    base, service = server
    page.set_default_timeout(5000)
    note(service, title="Alpha")
    page.goto(base)
    page.click(".note-open")
    page.click("dialog[open] >> text=Copy whisper")
    page.wait_for_selector("#messageToast >> text=Whisper copied.", state="visible")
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
    page.click("dialog[open] >> text=Copy whisper")
    page.wait_for_selector("#messageToast >> text=Whisper copied.", state="visible")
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
    page.locator("dialog[open] button:has-text('Copy whisper')").focus()
    page.keyboard.press("Enter")
    page.wait_for_selector("#messageToast >> text=Whisper copied.", state="visible")
    assert page.evaluate("document.activeElement.matches('button[data-copy]')")


def test_the_edit_dialog_can_clear_the_text(server, page):
    base, service = server
    page.set_default_timeout(5000)
    n = note(service, title="Alpha")
    page.goto(base)
    page.click('button[aria-label="Edit whisper"]')
    page.fill("dialog[open] #edit-body", "")
    page.click("dialog button[type=submit]")
    page.wait_for_function("!document.getElementById('dialog').open")
    assert service.get_note(n.id).body == ""


def test_the_card_icons_leave_the_title_the_full_width(server, page):
    base, service = server
    page.set_default_timeout(5000)
    note(service, title="Alpha")
    page.goto(base)
    title, card = (page.locator(s).bounding_box() for s in (".note-title", ".note-card"))
    assert title["width"] >= card["width"] - 36
    icons = page.locator(".note-actions").bounding_box()
    assert icons["x"] > title["x"] + title["width"] / 2 + 10  # its middle opens the note
    assert icons["y"] + icons["height"] <= title["y"] + 22 + 1  # only its first line is covered
    page.hover(".note-card")
    page.click('button[aria-label="Copy whisper"]')
    page.wait_for_selector("#messageToast >> text=Whisper copied.", state="visible")
    assert not dialog_open(page)


def test_the_card_icons_keep_their_own_space_on_a_touch_screen(server, page):
    base, service = server
    note(service, title="A long title that needs more than one line on a phone")
    note(service, body="No title, only a text that is wide enough to reach the icons")
    touch = page.context.browser.new_context(
        viewport={"width": 360, "height": 700}, has_touch=True, is_mobile=True)
    tab = touch.new_page()
    tab.goto(base)
    assert tab.evaluate("matchMedia('(hover: none)').matches")
    overlaps = tab.evaluate("""() => [...document.querySelectorAll(".note-card")].map((card) => {
        const icons = card.querySelector(".note-actions").getBoundingClientRect();
        const first = card.querySelector(".note-title") || card.querySelector(".note-body");
        const r = first.getBoundingClientRect();
        return r.right > icons.left && r.top < icons.bottom - 1;
    })""")
    ends = tab.evaluate("""() => [...document.querySelectorAll(".note-card")].map((card) =>
        card.getBoundingClientRect().right
        - card.querySelector(".note-actions").getBoundingClientRect().right)""")
    touch.close()
    assert overlaps == [False, False]
    assert all(0 <= gap < 17 for gap in ends), ends


def test_the_keyboard_opens_a_whisper_without_a_title(server, page):
    base, service = server
    page.set_default_timeout(5000)
    note(service, body="only text")
    page.goto(base)
    opener = page.locator(".note-open")
    assert opener.bounding_box()["width"] <= 1
    page.locator("input[name=color]:checked").focus()
    page.keyboard.press("Tab")
    page.keyboard.press("Tab")
    assert page.evaluate("document.activeElement.matches('.note-open')")
    assert opener.bounding_box()["height"] >= 44
    page.keyboard.press("Enter")
    page.wait_for_selector("dialog[open] .view-body")


def test_copy_whisper_is_at_the_left_end_of_the_dialog(server, page):
    base, service = server
    page.set_default_timeout(5000)
    note(service, title="Alpha")
    page.goto(base)
    page.click(".note-title")
    page.wait_for_selector("dialog[open] >> text=Copy whisper")
    foot, copy, close = (page.locator(f"dialog[open] .dlg-foot{s}").bounding_box()
                         for s in ("", " [data-copy]", " [data-close-dialog]"))
    assert copy["x"] - foot["x"] <= 25
    assert close["x"] - (copy["x"] + copy["width"]) > 60


def test_a_two_line_title_keeps_clear_of_the_edge_and_the_text(server, page):
    base, service = server
    note(service, title="Question about the recipe app and the garden planner")
    page.set_viewport_size({"width": 1280, "height": 900})
    page.goto(base)
    card, title, text = page.evaluate("""() => {
        const words = document.createRange();
        words.selectNodeContents(document.querySelector(".note-open"));
        return [document.querySelector(".note-card"), words, document.querySelector(".note-body")]
            .map((e) => { const r = e.getBoundingClientRect(); return [r.top, r.bottom]; });
    }""")
    assert title[1] - title[0] > 30  # two lines
    assert title[0] - card[0] >= 14 and text[0] - title[1] >= 6


def test_the_trash_buttons_stay_at_the_right_without_a_title(server, page):
    base, service = server
    service.delete_note(note(service).id, actor="mcp:agent", by="agent")
    page.goto(base + "/trash")
    card, buttons = (page.locator(s).bounding_box() for s in (".note-card", ".note-actions"))
    assert card["x"] + card["width"] - (buttons["x"] + buttons["width"]) < 20
