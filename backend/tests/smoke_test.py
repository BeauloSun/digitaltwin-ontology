"""Smoke test: exercise the FastAPI app end-to-end via TestClient."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

# Use a throwaway storage root to avoid polluting ~/.dataforge
os.environ["DATAFORGE_LOCAL_ROOT"] = tempfile.mkdtemp(prefix="dataforge-smoke-")

from fastapi.testclient import TestClient  # noqa: E402

from dataforge_engine.server import app  # noqa: E402

SAMPLE = Path(__file__).resolve().parents[1] / "sample_data" / "test_data.csv"


def main() -> None:
    with TestClient(app) as client:
        # health
        r = client.get("/health")
        assert r.status_code == 200, r.text
        print("health:", r.json())

        # upload
        with open(SAMPLE, "rb") as f:
            r = client.post(
                "/api/files/upload",
                files={"file": ("test_data.csv", f, "text/csv")},
            )
        assert r.status_code == 200, r.text
        upload = r.json()
        file_id = upload["file"]["file_id"]
        print(
            f"upload ok: file_id={file_id} rows={upload['file']['row_count']} cols={upload['file']['column_count']}"
        )
        assert upload["file"]["row_count"] == 1050

        # list
        r = client.get("/api/files")
        assert r.status_code == 200
        assert any(f["file_id"] == file_id for f in r.json()["files"])

        # preview
        r = client.get(f"/api/files/{file_id}/preview", params={"limit": 5})
        assert r.status_code == 200
        assert len(r.json()["rows"]) == 5
        print("preview ok")

        # remove duplicates
        r = client.post(
            "/api/transform/remove-duplicates",
            json={"file_id": file_id, "subset": None},
        )
        assert r.status_code == 200, r.text
        stats = r.json()["stats"]
        print(f"dedup: {stats['rows_before']} -> {stats['rows_after']}")
        assert stats["rows_after"] < stats["rows_before"]

        # fill nulls (mean) on salary
        r = client.post(
            "/api/transform/fill-nulls",
            json={"file_id": file_id, "column": "salary", "strategy": "mean"},
        )
        assert r.status_code == 200, r.text
        salary_schema = next(c for c in r.json()["schema"] if c["name"] == "salary")
        print(f"fill-nulls salary nulls: {salary_schema['null_count']}")
        assert salary_schema["null_count"] == 0

        # trim whitespace + standardize case on name
        r = client.post(
            "/api/transform/trim-whitespace", json={"file_id": file_id, "columns": ["name"]}
        )
        assert r.status_code == 200, r.text
        r = client.post(
            "/api/transform/standardize-case",
            json={"file_id": file_id, "columns": ["name"], "style": "title"},
        )
        assert r.status_code == 200, r.text
        print("trim+title-case ok")

        # filter rows
        r = client.post(
            "/api/transform/filter-rows",
            json={"file_id": file_id, "column": "age", "op": "gte", "value": 30},
        )
        assert r.status_code == 200, r.text
        print("filter ok, rows now:", r.json()["stats"]["rows_after"])

        # sort
        r = client.post(
            "/api/transform/sort",
            json={"file_id": file_id, "by": ["age"], "descending": True},
        )
        assert r.status_code == 200, r.text

        # download
        r = client.get(f"/api/files/{file_id}/download")
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/csv")
        print(f"download ok: {len(r.content)} bytes")

        # delete
        r = client.delete(f"/api/files/{file_id}")
        assert r.status_code == 200
        print("delete ok")

    print("\nALL SMOKE CHECKS PASSED")


if __name__ == "__main__":
    main()
