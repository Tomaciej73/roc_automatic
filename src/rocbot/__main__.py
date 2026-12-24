import asyncio
import os
from pathlib import Path

from rocbot.logging import Streams, configure, failure


def main():
    os.umask(0o077)
    root = Path(__file__).resolve().parents[2]
    try:
        configure(root / os.environ.get("ROC_LOG_DIR", "var/log"))
        with Streams():
            from rocbot.app import serve

            asyncio.run(serve())
    except Exception as exc:
        failure(None, "service", "startup_or_runtime", exc, level="CRITICAL")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
