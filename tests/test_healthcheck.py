import io
import json
import urllib.error

import pytest

from whisper import healthcheck


class FakeResponse(io.BytesIO):
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        return False


def test_check_accepts_ok(monkeypatch):
    monkeypatch.setattr(healthcheck.urllib.request, "urlopen",
                        lambda url, timeout: FakeResponse(json.dumps({"status": "ok"}).encode()))
    assert healthcheck.check() is True


def test_check_rejects_a_bad_body_and_an_error(monkeypatch):
    monkeypatch.setattr(healthcheck.urllib.request, "urlopen",
                        lambda url, timeout: FakeResponse(b'{"status": "unavailable"}'))
    assert healthcheck.check() is False

    def boom(url, timeout):
        raise urllib.error.URLError("refused")

    monkeypatch.setattr(healthcheck.urllib.request, "urlopen", boom)
    assert healthcheck.check() is False
