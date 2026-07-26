from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pymongo.errors import AutoReconnect

from manju_database import __main__ as cli


@pytest.mark.parametrize(
    ("database", "runner_name", "expected_role"),
    (
        ("mongodb", "_run_mongodb", "document_store"),
        ("s3", "_run_s3", "object_store"),
    ),
)
def test_check_dispatches_new_storage_runtimes(
    database: str,
    runner_name: str,
    expected_role: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[Path, str]] = []

    async def run(config_path: Path, *, role: str) -> int:
        calls.append((config_path, role))
        return 0

    monkeypatch.setattr(cli, runner_name, run)

    result = cli.main(
        [
            "check",
            "--database",
            database,
            "--config",
            "manju_database/config.local.toml",
        ]
    )

    assert result == 0
    assert calls == [(Path("manju_database/config.local.toml"), expected_role)]


@pytest.mark.parametrize("database", ("mongodb", "s3"))
def test_new_storage_runtimes_reject_schema_commands(database: str) -> None:
    with pytest.raises(SystemExit) as raised:
        cli.main(
            [
                "migrate",
                "--database",
                database,
                "--config",
                "manju_database/config.local.toml",
            ]
        )

    assert raised.value.code == 2


def test_mongodb_driver_errors_do_not_expose_uri(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    async def fail(*_args: Any, **_kwargs: Any) -> int:
        raise AutoReconnect("mongodb://user:very-secret@example.invalid/manju")

    monkeypatch.setattr(cli, "_run_mongodb", fail)

    with pytest.raises(SystemExit) as raised:
        cli.main(
            [
                "check",
                "--database",
                "mongodb",
                "--config",
                "manju_database/config.local.toml",
            ]
        )

    assert raised.value.code == 1
    error = capsys.readouterr().err
    assert "AutoReconnect" in error
    assert "very-secret" not in error
