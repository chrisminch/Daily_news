"""Structured per-run diagnostics for network collection and rendering."""
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
import json
import os
from pathlib import Path

_log = ContextVar("diagnostic_log", default=None)


@contextmanager
def run_log(run_id):
    directory = Path(os.getenv("STUDIO_DIAGNOSTICS", "state/diagnostics"))
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{run_id}.jsonl"
    with path.open("a", encoding="utf-8") as stream:
        token = _log.set(stream)
        try:
            yield path
        finally:
            _log.reset(token)


def record(event, **fields):
    stream = _log.get()
    if stream is not None:
        row = {"at": datetime.now(UTC).isoformat(timespec="milliseconds"), "event": event, **fields}
        stream.write(json.dumps(row, ensure_ascii=False) + "\n")
        stream.flush()


def error_fields(error):
    """Record stable fields without exception messages, payloads, or credentials."""
    status = getattr(error, "status_code", None)
    response = getattr(error, "response", None)
    if status is None and response is not None:
        status = response.status_code
    return {"error": type(error).__name__, "status": status}
