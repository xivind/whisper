import re

import pytest

from whisper.web.filters import ago, purges_in, utc

from .conftest import FIXED_NOW


def test_the_page_loads_nothing_from_the_internet(client):
    html = client.get("/").text
    urls = re.findall(r'(?:src|href)="([^"]+)"', html)
    assert urls
    assert not [u for u in urls if u.startswith(("http://", "https://", "//"))]
    assert not re.search(r"@import\s+url\(", html)


def test_our_assets_carry_the_commit(client):
    html = client.get("/").text
    assert "/static/app.css?v=test-commit" in html
    assert "/static/app.js?v=test-commit" in html
    assert "htmx-2.0.11.min.js" in html
    assert "bootstrap.min.css" in html


def test_the_shell_has_a_favicon_and_the_logo_in_the_wordmark(client):
    html = client.get("/").text
    assert '<link rel="icon" href="/static/favicon.svg" type="image/svg+xml">' in html
    assert '<link rel="apple-touch-icon" href="/static/apple-touch-icon.png">' in html
    wordmark = re.search(r'<a class="wordmark"[^>]*>(.*?)</a>', html, re.S).group(1)
    assert '<img src="/static/favicon.svg" alt="" width="28" height="28">' in wordmark
    assert '<span class="wordmark-text">Whisper</span>' in wordmark
    css = client.get("/static/app.css").text
    assert re.search(r"@media \(max-width: 575\.98px\) \{\s*\.wordmark-text \{", css)
    svg = client.get("/static/favicon.svg")
    assert svg.headers["content-type"].startswith("image/svg+xml")
    assert "#1d4ed8" in svg.text
    png = client.get("/static/apple-touch-icon.png")
    assert png.headers["content-type"] == "image/png"
    assert png.content[16:24] == (180).to_bytes(4, "big") * 2


def test_the_shell_has_one_dialog_and_one_popover_toast(client):
    html = client.get("/").text
    assert html.count('<dialog id="dialog"') == 1
    assert 'popover="manual"' in html
    assert 'id="messageToast"' in html
    assert 'id="toastMessage"' in html


def test_the_shell_has_a_confirm_dialog_instead_of_the_native_box(client):
    html = client.get("/").text
    assert html.count('<dialog id="confirmDialog"') == 1
    for part in ('id="confirmTitle"', 'id="confirmDetail"', 'id="confirmButton"',
                 '<form method="dialog"', 'value="confirm"'):
        assert part in html
    js = client.get("/static/app.js").text
    assert "htmx:confirm" in js and "event.detail.issueRequest" in js
    assert "window.confirm" not in js


def test_the_scripts_implement_the_mechanics(client):
    js = client.get("/static/app.js").text
    assert "showModal()" in js and "dialog.focus()" in js
    assert "showPopover()" in js
    assert "navigator.clipboard" in js and "execCommand" in js
    assert "responseHandling" in js
    css = client.get("/static/app.css").text
    assert ".htmx-request" in css and "@keyframes spin" in css
    assert "prefers-reduced-motion" in css


@pytest.mark.parametrize("then, text", [
    (FIXED_NOW, "just now"),
    (FIXED_NOW.replace(hour=11, minute=56), "4 minutes ago"),
    (FIXED_NOW.replace(hour=10), "2 hours ago"),
    (FIXED_NOW.replace(day=9), "yesterday"),
    (FIXED_NOW.replace(day=7), "3 days ago"),
])
def test_ago(then, text):
    assert ago(then, FIXED_NOW) == text


def test_ago_never_and_older_than_a_week():
    from datetime import timedelta

    assert ago(None, FIXED_NOW) == "never"
    assert ago(FIXED_NOW - timedelta(days=10), FIXED_NOW) == "2026-11-30"


def test_purges_in():
    from datetime import timedelta

    assert purges_in(FIXED_NOW + timedelta(hours=46), FIXED_NOW) == "46 hours"
    assert purges_in(FIXED_NOW + timedelta(minutes=30), FIXED_NOW) == "less than an hour"
    assert purges_in(None, FIXED_NOW) == "never"


def test_utc():
    assert utc(FIXED_NOW) == "2026-12-10 12:00 UTC"
    assert utc(FIXED_NOW, "Europe/Oslo") == "2026-12-10 13:00 CET"
    assert utc(None) == "never"


def test_ago_uses_the_display_time_zone():
    from datetime import datetime, timezone
    now = datetime(2026, 12, 10, 23, 30, tzinfo=timezone.utc)   # 00:30 on the 11th in Oslo
    then = datetime(2026, 12, 9, 22, 0, tzinfo=timezone.utc)    # 23:00 on the 9th in Oslo
    assert ago(then, now) == "yesterday"
    assert ago(then, now, "Europe/Oslo") == "2 days ago"
    old = datetime(2026, 11, 30, 23, 30, tzinfo=timezone.utc)
    assert ago(old, now, "Europe/Oslo") == "2026-12-01"
