"""Project roles, simulated plant flows and reference joins for the cement demo."""

import csv
import json
import subprocess
from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path


def _plant_layout() -> list[list[str]]:
    # Reuse the Twin's existing production chain, without replaying the old
    # fixture's conflicting entities, property values or sensor assignments.
    result = subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            """import {buildSeed} from './cement_factory_fixture.mjs';
            console.log(JSON.stringify(buildSeed().connections
              .filter(c => ['feeds', 'located_in'].includes(c.connection_type))
              .map(c => [c.source, c.connection_type, c.target])));""",
        ],
        cwd=Path(__file__).resolve().parents[2] / "scripts",
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(result.stdout)


def cement_edges(
    topics: dict[str, list[str]], props: dict[str, dict[str, str]], source: Path
) -> Iterable[tuple[str, str, str]]:
    edges: set[tuple[str, str, str]] = set()

    def link(a: str | None, verb: str, b: str | None) -> None:
        if a in props and b in props and a != b:
            edges.add((a, verb, b))

    def member(entity: str | None, project: str) -> None:
        if entity in props:
            edges.add((entity, "Member of", "proj-" + project))

    def index(topic: str, field: str) -> dict[str, str]:
        return {props[e][field]: e for e in topics[topic] if props[e].get(field)}

    for topic, roles in {
        "top-machinery": ("ops",),
        "top-buildings": ("ops",),
        "top-vehicles": ("logistics",),
        "top-sensors": ("iot",),
        "top-suppliers": ("commercial",),
        "top-batches": ("ops", "commercial"),
        "top-scale": ("logistics", "iot"),
        "top-client": ("commercial",),
        "top-site": ("logistics", "commercial"),
        "top-delivery": ("logistics", "commercial"),
        "top-logistics": ("logistics",),
        "top-maintenance": ("ops", "iot"),
        "top-driver-shift": ("ops", "logistics"),
        "top-costcentre": ("commercial", "energy"),
    }.items():
        for entity in topics[topic]:
            for role in roles:
                member(entity, role)

    for a, verb, b in _plant_layout():
        link(a, verb, b)
        member(a, "ops")
        member(b, "ops")

    # Match the three spellings emitted by the simulator, only when unique.
    aliases: dict[str, set[str]] = defaultdict(set)
    for machine in topics["top-machinery"]:
        row = props[machine]
        name = row["name"]
        initials = "".join(w[0] for w in name.split() if w[0].isalpha())
        digits = "".join(c for c in name if c.isdigit())
        for label in (
            name,
            name.upper().replace(" ", "-"),
            initials.upper() + digits,
            row["asset_code"],
        ):
            aliases[label].add(machine)
        if row["machine_type"] in {"kiln", "mill", "fan", "preheater", "cooler"}:
            member(machine, "energy")
        if machine.startswith("ent-mch-"):
            building = {
                "Mill Hall": "ent-millhall",
                "Packing House": "ent-packhouse",
                "Workshop": "ent-workshop",
                "Laboratory": "ent-lab",
            }.get(row["area_code"])
            link(machine, "located_in", building)
    machines = {key: next(iter(ids)) for key, ids in aliases.items() if len(ids) == 1}
    for sensor in topics["top-sensors"]:
        row = props[sensor]
        machine = machines.get(row["attached_asset_label"])
        link(sensor, "monitors", machine)
        member(machine, "iot")
        if row["measurement"] in {"emission", "power", "temperature"}:
            member(sensor, "energy")
            member(machine, "energy")
    for batch in topics["top-batches"]:
        link(batch, "Produced by", machines.get(props[batch]["source_line"]))

    staff = index("top-employees", "employee_number")
    shifts = index("top-driver-shift", "pattern_code")
    for person in topics["top-employees"]:
        row = props[person]
        department = row["department"]
        member(
            person,
            {"Administration": "commercial", "Logistics": "logistics"}.get(department, "ops"),
        )
        if row["job_title"] in {"Electrician", "Technician"}:
            member(person, "iot")
        if row["job_title"] in {"Kiln Operator", "Mill Operator"}:
            member(person, "energy")
        link(person, "Reports to", staff.get(row["manager_employee_number"]))
        pattern = row["shift_pattern"]
        link(person, "Works shift", shifts.get("SP-" + ("D" if pattern == "DAY" else pattern)))
    for schedule in topics["top-maintenance"]:
        row = props[schedule]
        link(schedule, "Services", machines.get(row["asset_reference"]))
        link(schedule, "Assigned to", staff.get(row["responsible_employee_number"]))

    clients = index("top-client", "account_reference")
    vehicles = index("top-vehicles", "fleet_number")
    for site in topics["top-site"]:
        link(site, "Site of", clients.get(props[site]["client_reference"]))
    for delivery in topics["top-delivery"]:
        row = props[delivery]
        link(delivery, "Destined for", row["site_reference"])
        link(delivery, "Dispatched on", vehicles.get(row["truck_reference"]))
        link(delivery, "Assigned to", staff.get(row["driver_employee_number"]))

    # A representative ticket per vehicle keeps the 93k-row scale feed readable.
    scales = index("top-scale", "scale_reference")
    with (source / "source_scale.wb_ticket.csv").open(encoding="utf-8", newline="") as f:
        seen = set()
        for ticket in csv.DictReader(f):
            truck = vehicles.get(ticket["fleet_number"])
            scale = scales.get(ticket["scale_ref"])
            if truck and scale and truck not in seen:
                link(truck, "Weighed at", scale)
                seen.add(truck)
    suppliers = index("top-suppliers", "supplier_code")
    batches = index("top-batches", "batch_reference")
    with (source / "source_supply.sp_delivery_receipt.csv").open(encoding="utf-8", newline="") as f:
        seen = set()
        for receipt in csv.DictReader(f):
            supplier = suppliers.get(receipt["supplier_code"])
            batch = batches.get(receipt["batch_ref"])
            if supplier and batch and supplier not in seen:
                link(supplier, "Supplies", batch)
                seen.add(supplier)
                if props[supplier]["material_supplied"] == "coal":
                    member(supplier, "energy")

    # Simulated campus and dispatch routes for the named Twin objects.
    for asset in ("ent-gate", "ent-warehouse", "ent-workshop", "ent-packhouse"):
        member(asset, "logistics")
    for asset in ("ent-office", "ent-warehouse", "ent-packhouse"):
        member(asset, "commercial")
    member("ent-office", "iot")
    for truck in ("ent-trk-101", "ent-trk-102", "ent-trk-103", "ent-trk-104", "ent-trk-106"):
        link("ent-warehouse", "Dispatches", truck)
        link(truck, "Passes through", "ent-gate")
    for vehicle in ("ent-trk-105", "ent-van-01"):
        link(vehicle, "Serviced at", "ent-workshop")
    link("ent-lab", "Tests output of", "ent-millhall")
    link("ent-office", "Coordinates", "ent-warehouse")
    link("ent-canteen", "Serves", "ent-office")
    return sorted(edges)
