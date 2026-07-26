"""CLI for one-shot, drain, and continuous semantic projection."""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from collections.abc import Sequence

from manju_backend.semantic_projection_composition import (
    SemanticProjectionCompositionSettings,
    load_semantic_projection_settings,
    open_semantic_projection_worker,
)
from manju_backend.semantic_projection_worker import (
    SemanticProjectionBatchError,
    SemanticProjectionWorker,
)
from manju_database.config import DatabaseConfigError

_LOGGER = logging.getLogger("manju.semantic_projection")


def main(argv: Sequence[str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    try:
        settings = load_semantic_projection_settings()
        return asyncio.run(_execute(arguments, settings))
    except KeyboardInterrupt:
        return 130
    except (DatabaseConfigError, ValueError) as error:
        print(f"semantic projector configuration failed: {error}", file=sys.stderr)
        return 2
    except SemanticProjectionBatchError as error:
        print(f"semantic projector batch failed: {error.reason}", file=sys.stderr)
        return 1
    except Exception as error:
        print(f"semantic projector failed: {type(error).__name__}", file=sys.stderr)
        return 1


async def _execute(
    arguments: argparse.Namespace,
    settings: SemanticProjectionCompositionSettings,
) -> int:
    async with open_semantic_projection_worker(settings) as worker:
        if arguments.command == "once":
            result = await worker.process_once()
            print(
                f"Semantic projection batch: claimed={result.claimed_count} "
                f"projected={result.projected_count}"
            )
            return 0
        if arguments.command == "drain":
            batches = claimed = projected = 0
            while arguments.max_batches is None or batches < arguments.max_batches:
                result = await worker.process_once()
                if result.empty:
                    break
                batches += 1
                claimed += result.claimed_count
                projected += result.projected_count
            print(
                f"Semantic projection drain: batches={batches} claimed={claimed} "
                f"projected={projected}"
            )
            return 0
        await run_continuously(worker, poll_interval_seconds=settings.poll_interval_seconds)
        return 0


async def run_continuously(
    worker: SemanticProjectionWorker,
    *,
    poll_interval_seconds: float,
    stop_event: asyncio.Event | None = None,
) -> None:
    while stop_event is None or not stop_event.is_set():
        try:
            result = await worker.process_once()
        except SemanticProjectionBatchError as error:
            _LOGGER.error(
                "Semantic projection returned for retry: claimed=%d reason=%s",
                error.claimed_count,
                error.reason,
            )
            await asyncio.sleep(poll_interval_seconds)
            continue
        if result.empty:
            await asyncio.sleep(poll_interval_seconds)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m manju_backend.semantic_projection_cli")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("once")
    drain = commands.add_parser("drain")
    drain.add_argument("--max-batches", type=int, default=None)
    commands.add_parser("run")
    return parser


if __name__ == "__main__":
    raise SystemExit(main())
