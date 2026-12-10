"""Docker health check: exit 0 only when GET /health says ok."""

import json
import sys
import urllib.request

URL = "http://127.0.0.1:8000/health"


def check(url: str = URL, timeout: float = 4.0) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return response.status == 200 and json.load(response).get("status") == "ok"
    except Exception:
        return False


def main() -> None:
    sys.exit(0 if check() else 1)


if __name__ == "__main__":
    main()
