"""Append-only JSONL adapter for the Usage Meter Port.

One line per provider attempt, in the same record shape the frontend dev server
writes for its own Ask calls, so a single file is the whole workspace's AI
spend ledger (see ``frontend/usageServer.ts``). A short line written to an
``O_APPEND`` handle is atomic on POSIX, so the API process and every worker can
share one path without coordination.

This is development-grade accounting. A deployed installation should send the
same events to whatever it already uses for metering, by supplying a different
``UsageMeter``; nothing above this module knows the ledger is a file.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path

from manju_backend.ports.usage_meter import UsageEvent, UsageMeter

USAGE_LEDGER_PATH = "MANJU_USAGE_LEDGER_PATH"
_MAX_LINE_BYTES = 4_096


class JsonlUsageMeter(UsageMeter):
    """Append one JSON object per event, never raising into the caller."""

    def __init__(self, path: Path | str) -> None:
        resolved = Path(path).expanduser()
        if not resolved.is_absolute():
            raise ValueError("usage ledger path must be absolute")
        self._path = resolved

    @property
    def path(self) -> Path:
        return self._path

    def record(self, event: UsageEvent) -> None:
        if not isinstance(event, UsageEvent):
            return
        try:
            line = json.dumps(
                {
                    "ts": datetime.now(UTC).isoformat(timespec="milliseconds"),
                    "use_case": event.use_case,
                    "provider": event.provider,
                    "model": event.model,
                    "outcome": event.outcome.value,
                    "requests": 1,
                    "items": event.items,
                    "latency_ms": round(event.latency_ms, 3),
                    "input_tokens": event.input_tokens,
                    "cached_input_tokens": event.cached_input_tokens,
                    "output_tokens": event.output_tokens,
                    "detail": event.detail,
                },
                ensure_ascii=False,
                separators=(",", ":"),
            )
            payload = (line + "\n").encode()
            if len(payload) > _MAX_LINE_BYTES:
                # Beyond one atomic append; a truncated ledger line would
                # corrupt every later read, so drop this event instead.
                return
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with open(self._path, "ab") as handle:
                handle.write(payload)
        except (OSError, TypeError, ValueError):
            # Metering is an observation of work that already happened.
            return


def usage_meter_from_environment(
    environ: dict[str, str] | os._Environ[str] | None = None,
) -> JsonlUsageMeter | None:
    """Build the ledger meter when an operator configured a path, else None."""

    environment = os.environ if environ is None else environ
    raw = environment.get(USAGE_LEDGER_PATH)
    if raw is None or not raw.strip():
        return None
    try:
        return JsonlUsageMeter(raw.strip())
    except ValueError:
        return None


__all__ = ["USAGE_LEDGER_PATH", "JsonlUsageMeter", "usage_meter_from_environment"]
