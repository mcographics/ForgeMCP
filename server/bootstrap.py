# SPDX-License-Identifier: MIT
"""Observable entry point for the existing ForgeMCP stdio server."""

import json
import os
import sys
import time
from datetime import datetime, timezone

_START = time.monotonic_ns()


def _mark(event: str) -> None:
    stamp = time.monotonic_ns()
    record = json.dumps({
        "component": "forgemcp_bootstrap",
        "event": event,
        "utc": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "pid": os.getpid(),
        "ppid": os.getppid(),
        "utc_ns": time.time_ns(),
        "monotonic_ns": stamp,
        "elapsed_ms": (stamp - _START) // 1_000_000,
    }) + "\n"
    try:
        sys.stderr.write(record)
        sys.stderr.flush()
    except OSError:
        pass
    try:
        log_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "Saved", f"ForgeMCPBootstrap-{os.getpid()}.jsonl")
        os.makedirs(os.path.dirname(log_path), exist_ok=True)
        with open(log_path, "a", encoding="utf-8") as log:
            log.write(record)
    except OSError:
        pass


def main() -> None:
    _mark("python_entry")
    from server import main as application

    _mark("mcp_application_imported")
    application.main()


if __name__ == "__main__":
    main()
