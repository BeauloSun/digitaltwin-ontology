"""CLI entry points for one-shot, drain, and continuous Resource projection."""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from collections.abc import Sequence

from manju_backend.resource_projection_composition import (
    ResourceProjectionCompositionSettings,
    load_resource_projection_settings,
    open_resource_projection_worker,
)
from manju_backend.resource_projection_worker import (
    ResourceProjectionBatchError,
    ResourceProjectionWorker,
)
from manju_database.config import DatabaseConfigError

_LOGGER = logging.getLogger("manju.resource_projection")


def main(argv: Sequence[str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    try:
        settings = load_resource_projection_settings()
        return asyncio.run(_execute(arguments, settings))
    except KeyboardInterrupt:
        return 130
    except (DatabaseConfigError, ValueError) as error:
        print(f"resource projector configuration failed: {error}", file=sys.stderr)
        return 2
    except ResourceProjectionBatchError as error:
        print(f"resource projector batch failed: {error.reason}", file=sys.stderr)
        return 1
    except Exception as error:
        # Database and driver exceptions may include endpoints or credentials.
        print(f"resource projector failed: {type(error).__name__}", file=sys.stderr)
        return 1


async def _execute(
    arguments: argparse.Namespace,
    settings: ResourceProjectionCompositionSettings,
) -> int:
    async with open_resource_projection_worker(settings) as worker:
        if arguments.command == "once":
            result = await worker.process_once()
            print(
                "Resource projection batch: "
                f"claimed={result.claimed_count} "
                f"projected={result.projected_resource_count}"
            )
            return 0
        if arguments.command == "drain":
            result = await worker.drain(max_batches=arguments.max_batches)
            print(
                "Resource projection drain: "
                f"batches={result.batch_count} "
                f"claimed={result.claimed_count} "
                f"projected={result.projected_resource_count} "
                f"reached_empty={str(result.reached_empty).lower()}"
            )
            return 0

        await run_continuously(
            worker,
            poll_interval_seconds=settings.poll_interval_seconds,
        )
        return 0


async def run_continuously(
    worker: ResourceProjectionWorker,
    *,
    poll_interval_seconds: float,
    stop_event: asyncio.Event | None = None,
) -> None:
    if (
        isinstance(poll_interval_seconds, bool)
        or not isinstance(poll_interval_seconds, int | float)
        or not 0.05 <= poll_interval_seconds <= 60.0
    ):
        raise ValueError("poll_interval_seconds must be between 0.05 and 60")

    while stop_event is None or not stop_event.is_set():
        try:
            result = await worker.process_once()
        except ResourceProjectionBatchError as error:
            _LOGGER.error(
                "Resource projection batch returned for retry: claimed=%d reason=%s",
                error.claimed_count,
                error.reason,
            )
            await asyncio.sleep(poll_interval_seconds)
            continue
        if result.empty:
            await asyncio.sleep(poll_interval_seconds)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m manju_backend.resource_projection_cli")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("once", help="claim and process at most one outbox batch")

    drain = subparsers.add_parser("drain", help="process batches until the outbox is empty")
    drain.add_argument(
        "--max-batches",
        type=int,
        default=None,
        help="optional positive safety bound; reaching it does not imply an empty outbox",
    )

    subparsers.add_parser("run", help="poll continuously until interrupted")
    return parser


if __name__ == "__main__":
    raise SystemExit(main())
