"""Exercise the opt-in demo with small public records and no database."""

from collections import defaultdict
from pathlib import Path

import pytest

from experiment.loader import demo_cement
from experiment.loader.demo_bank import bank_edges
from experiment.loader.demo_connections import build_edges


def test_cement_sensor_aliases_and_production_flows(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(demo_cement, "_plant_layout", lambda: [["line", "feeds", "mill"]])
    for file in ("source_scale.wb_ticket.csv", "source_supply.sp_delivery_receipt.csv"):
        (tmp_path / file).touch()
    topics = defaultdict(list)
    topics["top-machinery"] = ["line", "mill"]
    topics["top-sensors"] = ["probe", "meter", "unknown"]
    props = {
        "line": {"name": "Packing Line 1", "asset_code": "P1", "machine_type": "packer"},
        "mill": {"name": "Mill 2", "asset_code": "M2", "machine_type": "mill"},
        "probe": {"attached_asset_label": "PL1", "measurement": "temperature"},
        "meter": {"attached_asset_label": "MILL-2", "measurement": "power"},
        "unknown": {"attached_asset_label": "missing", "measurement": "power"},
    }
    edges = set(demo_cement.cement_edges(topics, props, tmp_path))
    assert ("line", "feeds", "mill") in edges
    assert ("line", "Member of", "proj-iot") in edges
    assert ("line", "Member of", "proj-energy") in edges
    assert {edge for edge in edges if edge[1] == "monitors"} == {
        ("probe", "monitors", "line"),
        ("meter", "monitors", "mill"),
    }


def test_bank_membership_uses_unique_references_only() -> None:
    topics = {
        "top-branch": ["branch1", "branch2"],
        "top-account": ["account"],
        "top-cust-retail": ["client"],
    }
    props = {
        "branch1": {"branch_code": "duplicate"},
        "branch2": {"branch_code": "duplicate"},
        "account": {"holder_reference": "client", "branch_code": "duplicate"},
        "client": {"segment": "private"},
    }
    edges = set(bank_edges(topics, props))
    assert ("account", "Held by", "client") in edges
    assert ("account", "Member of", "proj-retail") in edges
    assert ("client", "Member of", "proj-wealth") in edges
    assert not any(relation == "Booked at" for _, relation, _ in edges)


def test_wrong_scenario_is_rejected_before_loading_rows(tmp_path: Path) -> None:
    directory = tmp_path / "entities"
    directory.mkdir()
    (directory / "model.json").write_text('{"dataset": "bank"}', encoding="utf-8")
    with pytest.raises(ValueError, match="Wrong scenario"):
        build_edges(tmp_path, "cement")
