"""Validate and benchmark Manju's configured embedding adapter against a real API."""

from __future__ import annotations

import argparse
import asyncio
import math
import os
import statistics
import sys
import time
from collections.abc import Sequence

from manju_backend.adapters import (
    OpenAICompatibleEmbeddingProvider,
    OpenAIEmbeddingSettings,
)
from manju_backend.ports import EmbeddingProviderUnavailable, EmbeddingRequest


def main(argv: Sequence[str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    try:
        latencies = asyncio.run(_benchmark(arguments))
    except EmbeddingProviderUnavailable as error:
        reason = error.args[0] if error.args else type(error).__name__
        print(f"Embedding API check failed: {reason}", file=sys.stderr)
        return 1
    except ValueError as error:
        print(f"Embedding API check failed: {error}", file=sys.stderr)
        return 1

    print(
        "Embedding API ready: "
        f"model={arguments.model} dimensions={arguments.dimensions} "
        f"batch_size={arguments.batch_size} runs={arguments.runs}"
    )
    first_ms = latencies[0]
    if len(latencies) == 1:
        print(f"Latency: first={first_ms:.1f}ms")
    else:
        warm = latencies[1:]
        warm_p95 = (
            warm[0]
            if len(warm) == 1
            else statistics.quantiles(warm, n=20, method="inclusive")[18]
        )
        print(
            f"Latency: first={first_ms:.1f}ms "
            f"warm_median={statistics.median(warm):.1f}ms "
            f"warm_p95={warm_p95:.1f}ms "
            f"warm_min={min(warm):.1f}ms warm_max={max(warm):.1f}ms"
        )
    return 0


async def _benchmark(arguments: argparse.Namespace) -> list[float]:
    settings = OpenAIEmbeddingSettings(
        endpoint=arguments.endpoint,
        model=arguments.model,
        dimensions=arguments.dimensions,
        api_key=os.getenv("MANJU_EMBEDDING_API_KEY"),
        timeout_seconds=arguments.timeout_seconds,
        batch_size=arguments.batch_size,
    )
    latencies: list[float] = []
    async with OpenAICompatibleEmbeddingProvider(settings) as provider:
        for run_index in range(arguments.runs):
            request = EmbeddingRequest(
                tuple(
                    f"Manju semantic search health check {run_index + 1}.{item_index + 1}"
                    for item_index in range(arguments.batch_size)
                )
            )
            started_at = time.perf_counter()
            result = await provider.embed(request)
            latencies.append((time.perf_counter() - started_at) * 1_000)
            if len(result.embeddings) != arguments.batch_size:
                raise ValueError("adapter returned an unexpected embedding count")
            if any(len(embedding) != arguments.dimensions for embedding in result.embeddings):
                raise ValueError("adapter returned an unexpected embedding dimension")
    return latencies


def _positive_int(value: str) -> int:
    parsed = int(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return parsed


def _positive_float(value: str) -> float:
    parsed = float(value)
    if not math.isfinite(parsed) or parsed <= 0:
        raise argparse.ArgumentTypeError("must be a positive number")
    return parsed


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--endpoint",
        default=os.getenv(
            "MANJU_EMBEDDING_ENDPOINT",
            "http://127.0.0.1:11434/v1/embeddings",
        ),
    )
    parser.add_argument(
        "--model",
        default=os.getenv("MANJU_EMBEDDING_MODEL", "qwen3-embedding:0.6b"),
    )
    parser.add_argument(
        "--dimensions",
        type=_positive_int,
        default=os.getenv("MANJU_EMBEDDING_DIMENSIONS", "1024"),
    )
    parser.add_argument("--runs", type=_positive_int, default=5)
    parser.add_argument("--batch-size", type=_positive_int, default=1)
    parser.add_argument(
        "--timeout-seconds",
        type=_positive_float,
        default=os.getenv("MANJU_EMBEDDING_TIMEOUT_SECONDS", "10"),
    )
    return parser


if __name__ == "__main__":
    raise SystemExit(main())
