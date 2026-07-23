"""CLI for Semantic Card generation and PostgreSQL-to-Neo4j projection."""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from collections.abc import Sequence

from manju_backend.ports.semantic_card import (
    SemanticCardGeneratorProfileActivationStatus,
)
from manju_backend.semantic_card_composition import (
    SemanticCardCompositionSettings,
    SemanticCardWorkers,
    load_semantic_card_settings,
    open_semantic_card_workers,
)
from manju_backend.semantic_card_worker import SemanticCardProjectionBatchError
from manju_database.config import DatabaseConfigError

_LOGGER = logging.getLogger("manju.semantic_card")


def main(argv: Sequence[str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    try:
        settings = load_semantic_card_settings()
        return asyncio.run(_execute(arguments, settings))
    except KeyboardInterrupt:
        return 130
    except (DatabaseConfigError, ValueError) as error:
        print(f"Semantic Card configuration failed: {error}", file=sys.stderr)
        return 2
    except SemanticCardProjectionBatchError as error:
        print(f"Semantic Card projection failed: {error.reason}", file=sys.stderr)
        return 1
    except Exception as error:
        # Provider/database exceptions can contain source text, endpoints, or
        # credentials. Keep the process boundary diagnostic deliberately narrow.
        print(f"Semantic Card worker failed: {type(error).__name__}", file=sys.stderr)
        return 1


async def _execute(
    arguments: argparse.Namespace,
    settings: SemanticCardCompositionSettings,
) -> int:
    async with open_semantic_card_workers(settings) as workers:
        if arguments.command == "profile":
            state = await workers.generator.get_profile()
            print(
                "Semantic Card generator profile: "
                f"profile={state.generator_profile_hash or 'none'} "
                f"revision={state.activation_revision}"
            )
            return 0
        if arguments.command == "activate-profile":
            outcome = await workers.generator.activate_profile(
                expected_activation_revision=arguments.expected_revision,
                expected_generator_profile_hash=_expected_profile_hash(
                    arguments.expected_profile_hash
                ),
            )
            print(
                "Semantic Card generator profile: "
                f"status={outcome.status.value} "
                f"profile={outcome.state.generator_profile_hash or 'none'} "
                f"revision={outcome.state.activation_revision} "
                f"cancelled={outcome.cancelled_generation_count}"
            )
            return (
                2
                if outcome.status
                is SemanticCardGeneratorProfileActivationStatus.CONFLICT
                else 0
            )
        if arguments.command == "once":
            generation = await workers.generator.process_once()
            projection = await workers.projector.process_once()
            print(
                "Semantic Card batch: "
                f"generated={generation.published_count} "
                f"generation_retries={generation.retry_count} "
                f"projected={projection.projected_count}"
            )
            return 0
        if arguments.command == "drain":
            cycles = generated = projected = retries = 0
            while arguments.max_cycles is None or cycles < arguments.max_cycles:
                generation = await workers.generator.process_once()
                projection = await workers.projector.process_once()
                cycles += 1
                generated += generation.published_count
                projected += projection.projected_count
                retries += generation.retry_count
                if generation.empty and projection.empty:
                    break
            print(
                "Semantic Card drain: "
                f"cycles={cycles} generated={generated} projected={projected} "
                f"generation_retries={retries}"
            )
            return 0

        await run_continuously(
            workers,
            poll_interval_seconds=settings.poll_interval_seconds,
        )
        return 0


async def run_continuously(
    workers: SemanticCardWorkers,
    *,
    poll_interval_seconds: float,
    stop_event: asyncio.Event | None = None,
) -> None:
    if (
        isinstance(poll_interval_seconds, bool)
        or not isinstance(poll_interval_seconds, int | float)
        or not 0.05 <= poll_interval_seconds <= 60
    ):
        raise ValueError("poll_interval_seconds must be between 0.05 and 60")
    async with asyncio.TaskGroup() as tasks:
        tasks.create_task(
            _run_generation_loop(
                workers,
                poll_interval_seconds=poll_interval_seconds,
                stop_event=stop_event,
            )
        )
        tasks.create_task(
            _run_projection_loop(
                workers,
                poll_interval_seconds=poll_interval_seconds,
                stop_event=stop_event,
            )
        )


async def _run_generation_loop(
    workers: SemanticCardWorkers,
    *,
    poll_interval_seconds: float,
    stop_event: asyncio.Event | None,
) -> None:
    while stop_event is None or not stop_event.is_set():
        result = await workers.generator.process_once()
        if result.retry_count:
            _LOGGER.warning(
                "Semantic Card generation items returned for retry: count=%d",
                result.retry_count,
            )
        if result.rejected_count:
            _LOGGER.error(
                "Semantic Card generation requests rejected and retained for retry: count=%d",
                result.rejected_count,
            )
        if result.empty:
            await asyncio.sleep(poll_interval_seconds)


async def _run_projection_loop(
    workers: SemanticCardWorkers,
    *,
    poll_interval_seconds: float,
    stop_event: asyncio.Event | None,
) -> None:
    while stop_event is None or not stop_event.is_set():
        try:
            result = await workers.projector.process_once()
        except SemanticCardProjectionBatchError as error:
            _LOGGER.error(
                "Semantic Card projection returned for retry: claimed=%d reason=%s",
                error.claimed_count,
                error.reason,
            )
            await asyncio.sleep(poll_interval_seconds)
            continue
        if result.empty:
            await asyncio.sleep(poll_interval_seconds)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m manju_backend.semantic_card_cli")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("once")
    drain = commands.add_parser("drain")
    drain.add_argument("--max-cycles", type=int, default=None)
    commands.add_parser("run")
    commands.add_parser("profile")
    activate = commands.add_parser("activate-profile")
    activate.add_argument("--expected-revision", required=True, type=int)
    activate.add_argument(
        "--expected-profile-hash",
        required=True,
        help="expected active profile hash, or 'none' before first activation",
    )
    return parser


def _expected_profile_hash(value: str) -> str | None:
    normalized = value.strip()
    if normalized.casefold() == "none":
        return None
    if not normalized:
        raise ValueError("expected profile hash must not be blank")
    return normalized


if __name__ == "__main__":
    raise SystemExit(main())
