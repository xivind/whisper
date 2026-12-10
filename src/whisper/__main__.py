"""python -m whisper: the container's entry point."""

import uvicorn

from whisper.logging_setup import uvicorn_log_config


def main() -> None:
    uvicorn.run("whisper.main:app_from_env", factory=True, host="0.0.0.0", port=8000,
                log_config=uvicorn_log_config(), proxy_headers=False)


if __name__ == "__main__":
    main()
