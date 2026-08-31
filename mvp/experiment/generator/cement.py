"""Cement dataset generator — see cement_data_description.md (spec version cement-v1).

Preserves the 44 entity IDs bound by the digital-twin view (decision D-Q5) so
frontend/src/views/twin/sceneConfig.ts keeps working untouched.
"""

from __future__ import annotations

import random
from datetime import date, timedelta
from pathlib import Path

from .common import (
    AS_OF,
    HISTORY_END,
    HISTORY_START,
    DefectLedger,
    EntityRecord,
    LatentRelationship,
    Manifest,
    ProjectSpec,
    SealedReference,
    Streams,
    SystemFormat,
    TableWriter,
    TopicSpec,
    business_days,
    daterange,
    random_date,
    seed_for,
)
from .documents import DocumentBuilder
from .entity_layer import EntityLayer
from .noise import Noise, NoiseConfig

SPEC_VERSION = "cement-v1"

#: Entity IDs hard-bound by frontend/src/views/twin/sceneConfig.ts — preserved verbatim (D-Q5).
TWIN_MACHINERY = {
    "ent-kiln-1": "Kiln Line 1",
    "ent-kiln-2": "Kiln Line 2",
    "ent-cmill-1": "Cement Mill 1",
    "ent-cmill-2": "Cement Mill 2",
    "ent-rmill-01": "Raw Mill 1",
    "ent-crush-01": "Primary Crusher",
    "ent-cool-01": "Clinker Cooler 1",
    "ent-preh-01": "Preheater Tower 1",
    "ent-pack-1": "Packing Line 1",
    "ent-pack-2": "Packing Line 2",
}
TWIN_BUILDINGS = {
    "ent-canteen": "Canteen",
    "ent-gate": "Main Gate",
    "ent-lab": "Quality Laboratory",
    "ent-millhall": "Mill Hall",
    "ent-office": "Administration Office",
    "ent-packhouse": "Packing House",
    "ent-warehouse": "Finished Goods Warehouse",
    "ent-workshop": "Maintenance Workshop",
    "ent-silo-a": "Clinker Silo A",
    "ent-silo-b": "Clinker Silo B",
    "ent-silo-c": "Cement Silo C",
}
TWIN_VEHICLES = {
    "ent-trk-101": "Bulk Tanker 101",
    "ent-trk-102": "Bulk Tanker 102",
    "ent-trk-103": "Bulk Tanker 103",
    "ent-trk-104": "Flatbed Truck 104",
    "ent-trk-105": "Flatbed Truck 105",
    "ent-trk-106": "Bulk Tanker 106",
    "ent-van-01": "Service Van 01",
    "ent-flt-01": "Forklift 01",
    "ent-flt-02": "Forklift 02",
    "ent-exc-01": "Excavator 01",
    "ent-exc-02": "Excavator 02",
}
TWIN_SENSORS = {f"ent-sm-{index:02d}": f"Sensor Module {index:02d}" for index in range(1, 13)}

MACHINE_KINDS = (
    ("Belt Conveyor", "conveyor"),
    ("Bucket Elevator", "elevator"),
    ("Bag Filter", "filter"),
    ("ID Fan", "fan"),
    ("Air Compressor", "compressor"),
    ("Screw Conveyor", "conveyor"),
    ("Rotary Feeder", "feeder"),
    ("Dust Collector", "filter"),
    ("Ball Mill", "mill"),
    ("Coal Mill", "mill"),
    ("Vertical Roller Mill", "mill"),
    ("Clinker Breaker", "crusher"),
)
SENSOR_KINDS = (
    ("Thermocouple", "temperature", "degC", 40.0, 1450.0),
    ("Pressure Transmitter", "pressure", "kPa", -8.0, 320.0),
    ("Vibration Probe", "vibration", "mm/s", 0.2, 22.0),
    ("Flow Meter", "flow", "t/h", 0.0, 420.0),
    ("Load Cell", "weight", "t", 0.0, 60.0),
    ("Gas Analyser", "emission", "mg/Nm3", 0.0, 900.0),
    ("Level Radar", "level", "%", 0.0, 100.0),
    ("Power Meter", "power", "kW", 0.0, 6200.0),
)
AREAS = ("Kiln Line", "Mill Hall", "Packing House", "Quarry", "Yard", "Workshop", "Laboratory")
GIVEN = (
    "Amara",
    "Wei",
    "Daniel",
    "Priya",
    "Tomas",
    "Fatima",
    "Kwame",
    "Ingrid",
    "Rafael",
    "Sofia",
    "Hassan",
    "Mei",
    "Oliver",
    "Nadia",
    "Jonas",
    "Chidi",
    "Elena",
    "Marcus",
    "Yuki",
    "Aisha",
    "Peter",
    "Lucia",
    "Samuel",
    "Anna",
    "Ibrahim",
    "Clara",
    "Victor",
    "Rina",
    "Paulo",
    "Grace",
)
SURNAME = (
    "Okonkwo",
    "Zhang",
    "Muller",
    "Sharma",
    "Novak",
    "Haddad",
    "Mensah",
    "Larsen",
    "Costa",
    "Rossi",
    "Ali",
    "Chen",
    "Brennan",
    "Kaur",
    "Berg",
    "Eze",
    "Petrov",
    "Walsh",
    "Tanaka",
    "Diallo",
    "Kowalski",
    "Silva",
    "Adeyemi",
    "Lindqvist",
    "Rahman",
    "Fischer",
    "Moreau",
)
SUPPLIER_STEMS = (
    "Ferro",
    "Granite",
    "Limestone",
    "Apex",
    "Northwind",
    "Delta",
    "Sierra",
    "Pioneer",
    "Vulcan",
    "Meridian",
    "Cascade",
    "Ironbridge",
    "Redstone",
    "Bluepeak",
    "Sandhill",
    "Quarryman",
)
SUPPLIER_TAILS = ("Supplies", "Minerals Ltd", "Aggregates", "Trading Co", "Industrial", "Materials")
CLIENT_STEMS = (
    "Harbour",
    "Metro",
    "Crestline",
    "Skyward",
    "Foundation",
    "Union",
    "Palmgrove",
    "Eastgate",
    "Riverbend",
    "Summit",
    "Ironclad",
    "Brightway",
    "Stonebridge",
    "Vantage",
    "Keystone",
)
CLIENT_TAILS = ("Construction", "Builders", "Infrastructure", "Developments", "Civil Works")
PRODUCT_GRADES = ("OPC 42.5N", "OPC 52.5R", "PPC 32.5", "SRC 42.5", "White Cement 52.5")

HANDOVER_CAUSES = (
    "Cause traced to wet raw meal from silo B.",
    "Root cause not established; monitoring.",
    "Blockage cleared with air cannon.",
)
TECHNICIAN_SYMPTOMS = (
    "vibration alarm",
    "high bearing temperature",
    "oil leak",
    "motor trip",
)
TECHNICIAN_ACTIONS = (
    "Replaced bearing and re-aligned coupling.",
    "Topped up lubricant; recommend full overhaul next outage.",
    "Cleaned filter and reset trip.",
)
QC_FINDINGS = (
    "28-day strength below specification.",
    "SO3 above the control limit.",
    "Blaine fineness out of range.",
)
QC_CAUSES = ("clinker factor drift", "gypsum moisture", "mill separator setting")

#: Source-system format divergence — internally consistent, mutually inconsistent (D-11).
FORMATS = {
    "source_assets": SystemFormat("iso", "major", "given_surname", "iso2"),
    "source_maint": SystemFormat("dmy", "major", "surname_given", "iso2", null_token="N/A"),
    "source_kiln": SystemFormat("iso", "major", "upper", "iso2"),
    "source_fleet": SystemFormat("dmy", "major", "given_surname", "iso3"),
    "source_gps": SystemFormat("iso", "major", "given_surname", "iso2"),
    "source_sensors": SystemFormat("iso", "major", "given_surname", "iso2"),
    "source_scale": SystemFormat("compact", "minor", "upper", "iso2"),
    "source_hr": SystemFormat("dmon", "major", "surname_given", "full"),
    "source_supply": SystemFormat("dmy", "major", "upper", "iso3", null_token="-"),
    "source_quality": SystemFormat("iso", "major", "given_surname", "iso2"),
    "source_finance": SystemFormat("iso", "minor", "upper", "iso3"),
}


class CementGenerator:
    def __init__(self, root: Path, tier: str = "medium", scale: float = 1.0) -> None:
        self.root = root
        self.tier = tier
        self.scale = scale
        self.seed = seed_for("cement", tier, SPEC_VERSION)
        self.streams = Streams(self.seed)
        self.ledger = DefectLedger()
        self.noise = Noise(NoiseConfig("cement", tier), self.streams, self.ledger)
        self.layer = EntityLayer("cement")
        self.sealed = SealedReference()
        self.manifest = Manifest("cement", tier, SPEC_VERSION, self.seed)
        self.docs = DocumentBuilder(root, "cement", self.streams.get("documents"))
        # populated during entity construction, consumed by source builders
        self.machines: list[dict] = []
        self.buildings: list[dict] = []
        self.vehicles: list[dict] = []
        self.sensors: list[dict] = []
        self.employees: list[dict] = []
        self.suppliers: list[dict] = []
        self.batches: list[dict] = []
        self.scales: list[dict] = []
        self.clients: list[dict] = []
        self.sites: list[dict] = []
        self.deliveries: list[dict] = []
        self.maintenance: list[dict] = []
        self._writers: list[TableWriter] = []

    def n(self, value: int) -> int:
        return max(1, int(round(value * self.scale)))

    # -- entry point ---------------------------------------------------------------------------

    def build(self) -> Manifest:
        self._build_model()
        self._build_entities()
        self._build_sources()
        self._build_documents()
        self._finalise()
        return self.manifest

    # -- model ---------------------------------------------------------------------------------

    def _build_model(self) -> None:
        for spec in (
            ProjectSpec("proj-ops", "Plant Operations", "Kiln lines, mills and packing"),
            ProjectSpec("proj-iot", "Sensor & Telemetry", "Instrumentation and telemetry"),
            ProjectSpec("proj-energy", "Energy & Emissions", "Fuel, power and emissions"),
            ProjectSpec("proj-logistics", "Logistics & Delivery", "Fleet, sites and deliveries"),
            ProjectSpec("proj-commercial", "Commercial & Accounts", "Clients, suppliers, finance"),
        ):
            self.layer.add_project(spec)

        topics = (
            TopicSpec(
                "top-machinery",
                "Machinery",
                "Process equipment",
                "cem_machinery",
                (
                    ("asset_code", "text"),
                    ("machine_type", "text"),
                    ("manufacturer", "text"),
                    ("model_number", "text"),
                    ("area_code", "text"),
                    ("commissioned_on", "date"),
                    ("rated_capacity_tph", "decimal"),
                    ("power_rating_kw", "decimal"),
                    ("status", "text"),
                    ("last_overhaul_on", "date"),
                    ("criticality", "text"),
                ),
            ),
            TopicSpec(
                "top-buildings",
                "Buildings & Areas",
                "Plant structures",
                "cem_buildings",
                (
                    ("building_code", "text"),
                    ("building_type", "text"),
                    ("floor_area_m2", "decimal"),
                    ("built_year", "integer"),
                    ("occupancy_limit", "integer"),
                    ("area_code", "text"),
                    ("has_restricted_access", "boolean"),
                ),
            ),
            TopicSpec(
                "top-vehicles",
                "Vehicles",
                "Fleet",
                "cem_vehicles",
                (
                    ("fleet_number", "text"),
                    ("vehicle_type", "text"),
                    ("registration_plate", "text"),
                    ("make_model", "text"),
                    ("capacity_tonnes", "decimal"),
                    ("acquired_on", "date"),
                    ("odometer_km", "integer"),
                    ("status", "text"),
                    ("depot_area", "text"),
                ),
            ),
            TopicSpec(
                "top-sensors",
                "Sensors",
                "Instrumentation",
                "cem_sensors",
                (
                    ("sensor_tag", "text"),
                    ("sensor_type", "text"),
                    ("measurement", "text"),
                    ("unit", "text"),
                    ("attached_asset_label", "text"),
                    ("installed_on", "date"),
                    ("sample_interval_minutes", "integer"),
                    ("range_low", "decimal"),
                    ("range_high", "decimal"),
                    ("status", "text"),
                ),
            ),
            TopicSpec(
                "top-employees",
                "Employees",
                "Plant workforce",
                "cem_employees",
                (
                    ("employee_number", "text"),
                    ("full_name", "text"),
                    ("job_title", "text"),
                    ("department", "text"),
                    ("shift_pattern", "text"),
                    ("hired_on", "date"),
                    ("terminated_on", "date"),
                    ("employment_status", "text"),
                    ("manager_employee_number", "text"),
                    ("certification_note", "text"),
                ),
            ),
            TopicSpec(
                "top-suppliers",
                "Suppliers",
                "Raw material providers",
                "cem_suppliers",
                (
                    ("supplier_code", "text"),
                    ("supplier_name", "text"),
                    ("trading_name", "text"),
                    ("material_supplied", "text"),
                    ("country", "text"),
                    ("payment_terms_days", "integer"),
                    ("contract_reference", "text"),
                    ("onboarded_on", "date"),
                    ("contact_name", "text"),
                    ("contact_phone", "text"),
                ),
            ),
            TopicSpec(
                "top-batches",
                "Production Batches",
                "Clinker and cement batches",
                "cem_batches",
                (  # noqa: E501
                    ("batch_reference", "text"),
                    ("product_grade", "text"),
                    ("produced_on", "date"),
                    ("quantity_tonnes", "decimal"),
                    ("source_line", "text"),
                    ("clinker_factor", "decimal"),
                    ("qc_status", "text"),
                    ("strength_28d_mpa", "decimal"),
                    ("deviation_note", "text"),
                ),
            ),
            TopicSpec(
                "top-scale",
                "Weighbridges & Scales",
                "Weighing equipment",
                "cem_scales",
                (
                    ("scale_reference", "text"),
                    ("location_area", "text"),
                    ("capacity_tonnes", "decimal"),
                    ("calibration_date", "date"),
                    ("calibration_certificate_ref", "text"),
                    ("accuracy_class", "text"),
                    ("last_fault_on", "date"),
                    ("manual_entry_flag", "boolean"),
                ),
                parent_topic_id="top-sensors",
            ),
            TopicSpec(
                "top-client",
                "Clients",
                "Cement buyers",
                "cem_clients",
                (
                    ("client_name", "text"),
                    ("trading_name", "text"),
                    ("account_reference", "text"),
                    ("industry", "text"),
                    ("credit_terms_days", "integer"),
                    ("credit_limit", "decimal"),
                    ("primary_site_reference", "text"),
                    ("onboarded_on", "date"),
                    ("contact_name", "text"),
                    ("contact_phone", "text"),
                ),
            ),
            TopicSpec(
                "top-site",
                "Construction Sites",
                "Delivery destinations",
                "cem_sites",
                (
                    ("site_name", "text"),
                    ("address_line", "text"),
                    ("latitude", "decimal"),
                    ("longitude", "decimal"),
                    ("client_reference", "text"),
                    ("project_phase", "text"),
                    ("first_delivery_on", "date"),
                    ("expected_completion_on", "date"),
                    ("access_restriction_note", "text"),
                ),
                parent_topic_id="top-logistics",
            ),
            TopicSpec(
                "top-delivery",
                "Delivery Schedules",
                "Planned deliveries",
                "cem_deliveries",
                (
                    ("delivery_reference", "text"),
                    ("scheduled_date", "date"),
                    ("scheduled_window", "text"),
                    ("truck_reference", "text"),
                    ("driver_employee_number", "text"),
                    ("site_reference", "text"),
                    ("product_grade", "text"),
                    ("planned_tonnes", "decimal"),
                    ("status", "text"),
                ),
                parent_topic_id="top-logistics",
            ),
            TopicSpec(
                "top-maintenance",
                "Maintenance Schedules",
                "Preventive maintenance",
                "cem_maintenance",
                (
                    ("schedule_reference", "text"),
                    ("asset_reference", "text"),
                    ("maintenance_type", "text"),
                    ("interval_days", "integer"),
                    ("last_performed_on", "date"),
                    ("next_due_on", "date"),
                    ("responsible_employee_number", "text"),
                    ("work_order_note", "text"),
                ),
            ),
            TopicSpec(
                "top-driver-shift",
                "Driver Schedules",
                "Shift patterns",
                "cem_driver_shift",
                (
                    ("pattern_code", "text"),
                    ("pattern_name", "text"),
                    ("start_time", "text"),
                    ("end_time", "text"),
                    ("days_on", "integer"),
                    ("days_off", "integer"),
                    ("applies_to_department", "text"),
                ),
            ),
            TopicSpec(
                "top-costcentre",
                "Accounting Records",
                "Cost centres",
                "cem_costcentre",
                (
                    ("cost_centre_code", "text"),
                    ("account_name", "text"),
                    ("account_type", "text"),
                    ("period_basis", "text"),
                    ("owner_department", "text"),
                    ("annual_budget", "decimal"),
                ),
            ),
        )
        # the logistics container topic must exist before its children reference it
        self.layer.add_topic(
            TopicSpec(
                "top-logistics",
                "Logistics",
                "Logistics container",
                "cem_logistics",
                (("scope_note", "text"),),
            )
        )
        for topic in topics:
            self.layer.add_topic(topic)

    # -- entities ------------------------------------------------------------------------------

    def _build_entities(self) -> None:
        self._build_buildings()
        self._build_machinery()
        self._build_vehicles()
        self._build_employees()
        self._build_sensors()
        self._build_scales()
        self._build_suppliers()
        self._build_clients()
        self._build_sites()
        self._build_batches()
        self._build_deliveries()
        self._build_maintenance()
        self._build_static_topics()
        self._plant_identity_defects()

    def _build_buildings(self) -> None:
        rng = self.streams.get("entity:buildings")
        extra = self.n(30) - len(TWIN_BUILDINGS)
        items = list(TWIN_BUILDINGS.items())
        for index in range(max(0, extra)):
            items.append((f"ent-bld-{index + 1:03d}", f"{rng.choice(AREAS)} Store {index + 1}"))
        for resource_id, name in items:
            record = EntityRecord(
                resource_id=resource_id,
                topic_id="top-buildings",
                name=name,
                description=f"{name} at the integrated cement plant",
                properties={
                    "building_code": resource_id.replace("ent-", "B-").upper(),
                    "building_type": rng.choice(
                        ("production", "storage", "office", "utility", "laboratory")
                    ),
                    "floor_area_m2": round(rng.uniform(120, 8600), 1),
                    "built_year": rng.randrange(1978, 2021),
                    "occupancy_limit": rng.randrange(4, 180),
                    "area_code": rng.choice(AREAS),
                    "has_restricted_access": rng.random() < 0.3,
                },
            )
            self.layer.add_entity(record)
            self.buildings.append(
                {"id": resource_id, "name": name, "area": record.properties["area_code"]}
            )

    def _build_machinery(self) -> None:
        rng = self.streams.get("entity:machinery")
        items = list(TWIN_MACHINERY.items())
        target = self.n(120)
        index = 1
        while len(items) < target:
            kind, _ = MACHINE_KINDS[index % len(MACHINE_KINDS)]
            items.append((f"ent-mch-{index:03d}", f"{kind} {index:03d}"))
            index += 1
        for resource_id, name in items:
            machine_type = next(
                (kind for label, kind in MACHINE_KINDS if label in name),
                self._infer_machine_type(name),
            )
            building = rng.choice(self.buildings) if self.buildings else None
            commissioned = random_date(rng, date(1995, 1, 1), date(2025, 12, 31))
            record = EntityRecord(
                resource_id=resource_id,
                topic_id="top-machinery",
                name=name,
                description=f"{name} — {machine_type}",
                properties={
                    "asset_code": resource_id.replace("ent-", "").upper(),
                    "machine_type": machine_type,
                    "manufacturer": rng.choice(
                        ("FLSmidth", "ThyssenKrupp", "Sinoma", "KHD", "Loesche", "Gebr. Pfeiffer")
                    ),
                    "model_number": (
                        f"{rng.choice('ABCDEFGH')}{rng.randrange(100, 999)}-{rng.randrange(10, 99)}"
                    ),
                    "area_code": building["area"] if building else rng.choice(AREAS),
                    "commissioned_on": commissioned,
                    "rated_capacity_tph": round(rng.uniform(8, 420), 1),
                    "power_rating_kw": round(rng.uniform(15, 6200), 1),
                    "status": rng.choices(
                        ("running", "standby", "maintenance", "decommissioned"),
                        weights=(70, 15, 12, 3),
                    )[0],
                    "last_overhaul_on": random_date(rng, date(2023, 1, 1), HISTORY_END),
                    "criticality": rng.choices(("A", "B", "C"), weights=(25, 45, 30))[0],
                },
            )
            self.layer.add_entity(record)
            self.machines.append(
                {
                    "id": resource_id,
                    "name": name,
                    "type": machine_type,
                    "building": building["id"] if building else None,
                    "area": record.properties["area_code"],
                }
            )
            if building is not None:
                self.sealed.add(
                    LatentRelationship(
                        resource_id,
                        building["id"],
                        "located_in",
                        ["source_assets.as_machine.area_code"],
                    )
                )

    @staticmethod
    def _plate(rng) -> str:
        letters = "".join(rng.choice("ABCDEFGHJK") for _ in range(3))
        return f"{rng.choice('KLMNPQ')}{rng.randrange(100, 999)} {letters}"

    @staticmethod
    def _phone(rng) -> str:
        return f"+44 {rng.randrange(1000, 9999)} {rng.randrange(100000, 999999)}"

    @staticmethod
    def _street_address(rng) -> str:
        stem = rng.choice(("Mill", "Quarry", "Station", "Church", "Bridge"))
        kind = rng.choice(("Road", "Street", "Lane", "Way"))
        return f"{rng.randrange(1, 240)} {stem} {kind}"

    @staticmethod
    def _infer_machine_type(name: str) -> str:
        lowered = name.lower()
        for token, kind in (
            ("kiln", "kiln"),
            ("mill", "mill"),
            ("crusher", "crusher"),
            ("cooler", "cooler"),
            ("preheater", "preheater"),
            ("packing", "packer"),
            ("conveyor", "conveyor"),
        ):
            if token in lowered:
                return kind
        return "auxiliary"

    def _build_vehicles(self) -> None:
        rng = self.streams.get("entity:vehicles")
        items = list(TWIN_VEHICLES.items())
        target = self.n(95)
        index = 1
        while len(items) < target:
            kind = rng.choice(("Bulk Tanker", "Flatbed Truck", "Tipper", "Service Van", "Loader"))
            items.append((f"ent-veh-{index:03d}", f"{kind} {200 + index}"))
            index += 1
        for resource_id, name in items:
            vehicle_type = name.split()[0].lower()
            record = EntityRecord(
                resource_id=resource_id,
                topic_id="top-vehicles",
                name=name,
                description=f"{name} — plant fleet",
                properties={
                    "fleet_number": resource_id.replace("ent-", "").upper(),
                    "vehicle_type": vehicle_type,
                    "registration_plate": self._plate(rng),
                    "make_model": rng.choice(
                        (
                            "Volvo FH16",
                            "MAN TGS",
                            "Scania R500",
                            "Mercedes Arocs",
                            "Caterpillar 966",
                        )
                    ),
                    "capacity_tonnes": round(rng.uniform(3, 42), 1),
                    "acquired_on": random_date(rng, date(2014, 1, 1), date(2026, 1, 1)),
                    "odometer_km": rng.randrange(12_000, 890_000),
                    "status": rng.choices(("active", "workshop", "retired"), weights=(80, 15, 5))[
                        0
                    ],
                    "depot_area": rng.choice(("Yard", "Workshop", "Quarry")),
                },
            )
            self.layer.add_entity(record)
            self.vehicles.append({"id": resource_id, "name": name, "type": vehicle_type})

    def _build_employees(self) -> None:
        rng = self.streams.get("entity:employees")
        departments = (
            "Production",
            "Maintenance",
            "Quality",
            "Logistics",
            "Administration",
            "Health & Safety",
            "Quarry",
        )
        target = self.n(380)
        managers: list[str] = []
        for index in range(1, target + 1):
            given = rng.choice(GIVEN)
            surname = rng.choice(SURNAME)
            resource_id = f"ent-emp-{index:04d}"
            number = f"E{10_000 + index}"
            department = rng.choice(departments)
            hired = random_date(rng, date(2008, 1, 1), date(2026, 6, 1))
            terminated = None
            status = "active"
            if rng.random() < 0.09:
                terminated = random_date(rng, hired, HISTORY_END)
                status = "left"
            manager = rng.choice(managers) if managers and rng.random() < 0.85 else None
            record = EntityRecord(
                resource_id=resource_id,
                topic_id="top-employees",
                name=f"{given} {surname}",
                description=f"{department} staff member",
                properties={
                    "employee_number": number,
                    "full_name": f"{given} {surname}",
                    "job_title": rng.choice(
                        (
                            "Kiln Operator",
                            "Mill Operator",
                            "Shift Supervisor",
                            "Technician",
                            "QC Analyst",
                            "Driver",
                            "Weighbridge Clerk",
                            "Planner",
                            "Electrician",
                            "Mechanic",
                            "Plant Manager",
                            "Safety Officer",
                        )
                    ),
                    "department": department,
                    "shift_pattern": rng.choice(("A", "B", "C", "DAY")),
                    "hired_on": hired,
                    "terminated_on": terminated,
                    "employment_status": status,
                    "manager_employee_number": manager,
                    "certification_note": self._certification_note(rng, given, surname),
                },
            )
            self.layer.add_entity(record)
            self.employees.append(
                {
                    "id": resource_id,
                    "number": number,
                    "given": given,
                    "surname": surname,
                    "name": f"{given} {surname}",
                    "department": department,
                    "title": record.properties["job_title"],
                    "status": status,
                    "shift": record.properties["shift_pattern"],
                }
            )
            if manager:
                target_id = next(
                    (item["id"] for item in self.employees if item["number"] == manager), None
                )
                if target_id:
                    self.sealed.add(
                        LatentRelationship(
                            resource_id,
                            target_id,
                            "reports_to",
                            ["source_hr.hr_employee.manager_employee_number"],
                        )
                    )
            if index % 12 == 0:
                managers.append(number)

    @staticmethod
    def _certification_note(rng: random.Random, given: str, surname: str) -> str:
        if rng.random() < 0.55:
            return ""
        cert = rng.choice(
            (
                "confined space entry",
                "forklift licence",
                "hot work permit",
                "overhead crane operation",
                "LOTO authorisation",
                "ADR dangerous goods",
            )
        )
        return (
            f"{given} {surname} holds a current {cert} certificate, renewed "
            f"{rng.randrange(1, 28)}/{rng.randrange(1, 13)}/{rng.choice((2024, 2025, 2026))}."
        )

    def _build_sensors(self) -> None:
        rng = self.streams.get("entity:sensors")
        items = list(TWIN_SENSORS.items())
        target = self.n(260)
        index = 1
        while len(items) < target:
            items.append((f"ent-sen-{index:03d}", f"Sensor {index:03d}"))
            index += 1
        for position, (resource_id, name) in enumerate(items):
            kind, measurement, unit, low, high = SENSOR_KINDS[position % len(SENSOR_KINDS)]
            machine = rng.choice(self.machines) if self.machines else None
            # the label is written the way the *sensor registry* spells the asset, which is not
            # how the asset registry spells it — this is the §3.1 identity problem
            label = self._asset_label_variant(rng, machine["name"]) if machine else ""
            record = EntityRecord(
                resource_id=resource_id,
                topic_id="top-sensors",
                name=f"{name} — {measurement}",
                description=f"{kind} measuring {measurement}",
                properties={
                    "sensor_tag": f"{measurement[:2].upper()}-{position + 101:04d}",
                    "sensor_type": kind,
                    "measurement": measurement,
                    "unit": unit,
                    "attached_asset_label": label,
                    "installed_on": random_date(rng, date(2016, 1, 1), date(2026, 3, 1)),
                    "sample_interval_minutes": rng.choice((1, 5, 15, 60)),
                    "range_low": low,
                    "range_high": high,
                    "status": rng.choices(("online", "faulty", "offline"), weights=(88, 8, 4))[0],
                },
            )
            self.layer.add_entity(record)
            self.sensors.append(
                {
                    "id": resource_id,
                    "tag": record.properties["sensor_tag"],
                    "kind": kind,
                    "measurement": measurement,
                    "unit": unit,
                    "low": low,
                    "high": high,
                    "machine": machine["id"] if machine else None,
                    "interval": record.properties["sample_interval_minutes"],
                    "status": record.properties["status"],
                }
            )
            if machine is not None:
                self.sealed.add(
                    LatentRelationship(
                        resource_id,
                        machine["id"],
                        "monitors",
                        ["source_sensors.sn_sensor.attached_asset_label"],
                    )
                )

    @staticmethod
    def _asset_label_variant(rng: random.Random, name: str) -> str:
        """The same kiln is `Kiln Line 1`, `KILN-1`, or `K1` depending on which system you ask."""

        choice = rng.random()
        if choice < 0.4:
            return name
        if choice < 0.7:
            return name.upper().replace(" ", "-")
        compact = "".join(part[0] for part in name.split() if part[:1].isalpha())
        digits = "".join(character for character in name if character.isdigit())
        return f"{compact.upper()}{digits}"

    def _build_scales(self) -> None:
        rng = self.streams.get("entity:scales")
        for index in range(1, self.n(14) + 1):
            resource_id = f"ent-scl-{index:02d}"
            calibration = random_date(rng, date(2025, 1, 1), HISTORY_END)
            record = EntityRecord(
                resource_id=resource_id,
                topic_id="top-scale",
                name=f"Weighbridge {index}",
                description="Vehicle weighbridge",
                properties={
                    "scale_reference": f"WB-{index:02d}",
                    "location_area": rng.choice(("Main Gate", "Yard", "Quarry", "Packing House")),
                    "capacity_tonnes": rng.choice((40.0, 60.0, 80.0, 100.0)),
                    "calibration_date": calibration,
                    "calibration_certificate_ref": f"CAL-{calibration.year}-{index:03d}",
                    "accuracy_class": rng.choice(("III", "IIII")),
                    "last_fault_on": random_date(rng, date(2025, 6, 1), HISTORY_END)
                    if rng.random() < 0.4
                    else None,
                    "manual_entry_flag": rng.random() < 0.25,
                },
            )
            self.layer.add_entity(record)
            self.scales.append(
                {"id": resource_id, "ref": f"WB-{index:02d}", "drift": rng.uniform(-0.6, 0.6)}
            )

    def _build_suppliers(self) -> None:
        rng = self.streams.get("entity:suppliers")
        for index in range(1, self.n(85) + 1):
            stem = rng.choice(SUPPLIER_STEMS)
            tail = rng.choice(SUPPLIER_TAILS)
            name = f"{stem} {tail}"
            resource_id = f"ent-sup-{index:03d}"
            record = EntityRecord(
                resource_id=resource_id,
                topic_id="top-suppliers",
                name=name,
                description=f"Supplier of raw materials — {name}",
                properties={
                    "supplier_code": f"SUP-{index:04d}",
                    "supplier_name": name,
                    "trading_name": f"{stem} Group" if rng.random() < 0.3 else name,
                    "material_supplied": rng.choice(
                        (
                            "limestone",
                            "gypsum",
                            "iron ore",
                            "fly ash",
                            "clay",
                            "coal",
                            "slag",
                            "refractory brick",
                            "grinding media",
                            "packaging",
                        )
                    ),
                    "country": rng.choice(("GB", "DE", "TR", "IN", "ZA", "BR", "VN")),
                    "payment_terms_days": rng.choice((14, 30, 45, 60, 90)),
                    "contract_reference": f"CT-{rng.randrange(2020, 2027)}-{index:04d}",
                    "onboarded_on": random_date(rng, date(2012, 1, 1), date(2026, 5, 1)),
                    "contact_name": f"{rng.choice(GIVEN)} {rng.choice(SURNAME)}",
                    "contact_phone": self._phone(rng),
                },
            )
            self.layer.add_entity(record)
            self.suppliers.append(
                {
                    "id": resource_id,
                    "code": f"SUP-{index:04d}",
                    "name": name,
                    "trading_name": record.properties["trading_name"],
                    "material": record.properties["material_supplied"],
                }
            )

    def _build_clients(self) -> None:
        rng = self.streams.get("entity:clients")
        for index in range(1, self.n(120) + 1):
            name = f"{rng.choice(CLIENT_STEMS)} {rng.choice(CLIENT_TAILS)}"
            resource_id = f"ent-cli-{index:03d}"
            record = EntityRecord(
                resource_id=resource_id,
                topic_id="top-client",
                name=name,
                description=f"Cement customer — {name}",
                properties={
                    "client_name": name,
                    "trading_name": name.split()[0],
                    "account_reference": f"AC-{20_000 + index}",
                    "industry": rng.choice(
                        (
                            "civil engineering",
                            "residential",
                            "commercial",
                            "infrastructure",
                            "precast",
                            "roads",
                        )
                    ),
                    "credit_terms_days": rng.choice((0, 14, 30, 45, 60)),
                    "credit_limit": round(rng.uniform(25_000, 4_200_000), 2),
                    "primary_site_reference": "",
                    "onboarded_on": random_date(rng, date(2015, 1, 1), date(2026, 6, 1)),
                    "contact_name": f"{rng.choice(GIVEN)} {rng.choice(SURNAME)}",
                    "contact_phone": self._phone(rng),
                },
            )
            self.layer.add_entity(record)
            self.clients.append(
                {"id": resource_id, "name": name, "account": f"AC-{20_000 + index}"}
            )

    def _build_sites(self) -> None:
        rng = self.streams.get("entity:sites")
        for index in range(1, self.n(95) + 1):
            client = rng.choice(self.clients)
            resource_id = f"ent-site-{index:03d}"
            first = random_date(rng, HISTORY_START, date(2026, 3, 1))
            record = EntityRecord(
                resource_id=resource_id,
                topic_id="top-site",
                name=f"{client['name'].split()[0]} Site {index:03d}",
                description="Construction site served by the plant",
                properties={
                    "site_name": f"{client['name'].split()[0]} Site {index:03d}",
                    "address_line": self._street_address(rng),
                    "latitude": round(51.0 + rng.uniform(-0.9, 0.9), 6),
                    "longitude": round(-0.6 + rng.uniform(-0.9, 0.9), 6),
                    "client_reference": client["account"],
                    "project_phase": rng.choice(
                        ("groundworks", "superstructure", "fit-out", "completed")
                    ),
                    "first_delivery_on": first,
                    "expected_completion_on": first + timedelta(days=rng.randrange(90, 900)),
                    "access_restriction_note": self._access_note(rng),
                },
            )
            self.layer.add_entity(record)
            self.sites.append(
                {
                    "id": resource_id,
                    "client": client["id"],
                    "account": client["account"],
                    "lat": record.properties["latitude"],
                    "lon": record.properties["longitude"],
                }
            )
            self.sealed.add(
                LatentRelationship(
                    client["id"],
                    resource_id,
                    "owns_site",
                    ["source_finance.fi_client_invoice", "cem_sites.client_reference"],
                )
            )

    @staticmethod
    def _access_note(rng: random.Random) -> str:
        if rng.random() < 0.5:
            return ""
        return rng.choice(
            (
                "Deliveries before 07:00 are not permitted; residential street.",
                "Site access via the north gate only — south gate is locked after 15:00.",
                "Banksman required for all reversing manoeuvres on this site.",
                "Weight restriction on the approach bridge: 26 t gross.",
                "Contact the site agent 30 minutes before arrival; no unaccompanied entry.",
            )
        )

    def _build_batches(self) -> None:
        rng = self.streams.get("entity:batches")
        kilns = [
            item for item in self.machines if item["type"] in {"kiln", "mill"}
        ] or self.machines
        for index in range(1, self.n(180) + 1):
            produced = random_date(rng, HISTORY_START, HISTORY_END)
            line = rng.choice(kilns)
            resource_id = f"ent-bat-{index:04d}"
            qc_status = rng.choices(
                ("pass", "pass", "pass", "hold", "fail"), weights=(60, 20, 10, 7, 3)
            )[0]
            record = EntityRecord(
                resource_id=resource_id,
                topic_id="top-batches",
                name=f"Batch {produced.strftime('%Y%m%d')}-{index:04d}",
                description="Production batch",
                properties={
                    "batch_reference": f"B{produced.strftime('%y%m%d')}-{index:04d}",
                    "product_grade": rng.choice(PRODUCT_GRADES),
                    "produced_on": produced,
                    "quantity_tonnes": round(rng.uniform(180, 2400), 2),
                    "source_line": line["name"],
                    "clinker_factor": round(rng.uniform(0.62, 0.95), 3),
                    "qc_status": qc_status,
                    "strength_28d_mpa": round(rng.uniform(28, 62), 1),
                    "deviation_note": "",
                },
            )
            self.layer.add_entity(record)
            batch_suppliers = (
                rng.sample(self.suppliers, min(len(self.suppliers), rng.randrange(2, 5)))
                if self.suppliers
                else []
            )
            supplier = batch_suppliers[0] if batch_suppliers else None
            self.batches.append(
                {
                    "id": resource_id,
                    "ref": record.properties["batch_reference"],
                    "produced": produced,
                    "line": line["id"],
                    "grade": record.properties["product_grade"],
                    "qty": record.properties["quantity_tonnes"],
                    "qc": qc_status,
                    "supplier": supplier["id"] if supplier else None,
                }
            )
            self.sealed.add(
                LatentRelationship(
                    resource_id,
                    line["id"],
                    "produced_by",
                    ["source_kiln.kl_run_log", "source_quality.qc_batch"],
                )
            )
            for item in batch_suppliers:
                self.sealed.add(
                    LatentRelationship(
                        item["id"],
                        resource_id,
                        "supplied_material_for",
                        ["source_supply.sp_delivery_receipt", "source_quality.qc_batch"],
                    )
                )

    def _build_deliveries(self) -> None:
        rng = self.streams.get("entity:deliveries")
        drivers = [item for item in self.employees if item["title"] == "Driver"] or self.employees
        trucks = [
            item for item in self.vehicles if item["type"] in {"bulk", "flatbed", "tipper"}
        ] or self.vehicles
        for index in range(1, self.n(60) + 1):
            site = rng.choice(self.sites)
            truck = rng.choice(trucks)
            driver = rng.choice(drivers)
            scheduled = random_date(rng, date(2026, 1, 1), date(2026, 9, 30))
            resource_id = f"ent-del-{index:04d}"
            record = EntityRecord(
                resource_id=resource_id,
                topic_id="top-delivery",
                name=f"Delivery {index:04d}",
                description="Scheduled cement delivery",
                properties={
                    "delivery_reference": f"DL-{scheduled.strftime('%y%m')}-{index:04d}",
                    "scheduled_date": scheduled,
                    "scheduled_window": rng.choice(("06:00-10:00", "10:00-14:00", "14:00-18:00")),
                    "truck_reference": truck["id"].replace("ent-", "").upper(),
                    "driver_employee_number": driver["number"],
                    "site_reference": site["id"],
                    "product_grade": rng.choice(PRODUCT_GRADES),
                    "planned_tonnes": round(rng.uniform(6, 34), 1),
                    "status": rng.choice(("planned", "confirmed", "delivered", "cancelled")),
                },
            )
            self.layer.add_entity(record)
            self.deliveries.append(
                {
                    "id": resource_id,
                    "site": site["id"],
                    "truck": truck["id"],
                    "driver": driver["id"],
                    "date": scheduled,
                }
            )
            self.sealed.add(
                LatentRelationship(
                    truck["id"],
                    site["id"],
                    "served_site",
                    ["source_gps.gps_trip", "cem_deliveries.site_reference"],
                )
            )
            self.sealed.add(
                LatentRelationship(
                    driver["id"],
                    truck["id"],
                    "drove",
                    ["source_fleet.fl_assignment", "source_hr.hr_shift_roster"],
                )
            )
            self.sealed.add(
                LatentRelationship(
                    resource_id,
                    truck["id"],
                    "assigned_truck",
                    ["cem_deliveries.truck_reference"],
                )
            )
            self.sealed.add(
                LatentRelationship(
                    resource_id,
                    driver["id"],
                    "assigned_driver",
                    ["cem_deliveries.driver_employee_number"],
                )
            )
            self.sealed.add(
                LatentRelationship(
                    resource_id,
                    site["id"],
                    "delivers_to_site",
                    ["cem_deliveries.site_reference"],
                )
            )

    def _build_maintenance(self) -> None:
        rng = self.streams.get("entity:maintenance")
        technicians = [
            item for item in self.employees if item["department"] == "Maintenance"
        ] or self.employees
        for index in range(1, self.n(45) + 1):
            machine = rng.choice(self.machines)
            technician = rng.choice(technicians)
            last = random_date(rng, date(2025, 6, 1), HISTORY_END)
            interval = rng.choice((30, 60, 90, 180, 365))
            resource_id = f"ent-mnt-{index:03d}"
            record = EntityRecord(
                resource_id=resource_id,
                topic_id="top-maintenance",
                name=f"Maintenance schedule {index:03d}",
                description=f"Preventive maintenance for {machine['name']}",
                properties={
                    "schedule_reference": f"PM-{index:04d}",
                    # deliberately the *label* variant, not the resource id — identity problem
                    "asset_reference": self._asset_label_variant(rng, machine["name"]),
                    "maintenance_type": rng.choice(
                        ("lubrication", "inspection", "overhaul", "calibration", "replacement")
                    ),
                    "interval_days": interval,
                    "last_performed_on": last,
                    "next_due_on": last + timedelta(days=interval),
                    "responsible_employee_number": technician["number"],
                    "work_order_note": "",
                },
            )
            self.layer.add_entity(record)
            self.maintenance.append(
                {"id": resource_id, "machine": machine["id"], "technician": technician["id"]}
            )
            self.sealed.add(
                LatentRelationship(
                    resource_id,
                    machine["id"],
                    "covers_asset",
                    ["source_maint.mt_schedule.asset_reference"],
                )
            )

    def _build_static_topics(self) -> None:
        rng = self.streams.get("entity:static")
        patterns = (
            ("SP-A", "Morning A", "06:00", "14:00", 5, 2, "Production"),
            ("SP-B", "Afternoon B", "14:00", "22:00", 5, 2, "Production"),
            ("SP-C", "Night C", "22:00", "06:00", 4, 4, "Production"),
            ("SP-D", "Day Shift", "08:00", "17:00", 5, 2, "Administration"),
            ("SP-E", "Quarry Early", "05:00", "13:00", 6, 1, "Quarry"),
            ("SP-F", "Logistics Split", "04:00", "12:00", 5, 2, "Logistics"),
            ("SP-G", "Maintenance Day", "07:00", "16:00", 5, 2, "Maintenance"),
            ("SP-H", "Weekend Cover", "08:00", "20:00", 2, 5, "Production"),
        )
        for index, (code, name, start, end, on, off, dept) in enumerate(patterns, start=1):
            self.layer.add_entity(
                EntityRecord(
                    resource_id=f"ent-shift-{index:02d}",
                    topic_id="top-driver-shift",
                    name=name,
                    description=f"Shift pattern {code}",
                    properties={
                        "pattern_code": code,
                        "pattern_name": name,
                        "start_time": start,
                        "end_time": end,
                        "days_on": on,
                        "days_off": off,
                        "applies_to_department": dept,
                    },
                )
            )
        centres = (
            ("CC-1000", "Kiln Operations", "cost", "Production"),
            ("CC-2000", "Milling", "cost", "Production"),
            ("CC-3000", "Maintenance", "cost", "Maintenance"),
            ("CC-4000", "Logistics", "cost", "Logistics"),
            ("CC-5000", "Quality Control", "cost", "Quality"),
            ("CC-6000", "Administration", "overhead", "Administration"),
            ("CC-7000", "Quarry", "cost", "Quarry"),
            ("CC-8000", "Sales Revenue", "revenue", "Administration"),
        )
        for index, (code, name, kind, dept) in enumerate(centres, start=1):
            self.layer.add_entity(
                EntityRecord(
                    resource_id=f"ent-cc-{index:02d}",
                    topic_id="top-costcentre",
                    name=name,
                    description=f"Cost centre {code}",
                    properties={
                        "cost_centre_code": code,
                        "account_name": name,
                        "account_type": kind,
                        "period_basis": "monthly",
                        "owner_department": dept,
                        "annual_budget": round(rng.uniform(180_000, 12_000_000), 2),
                    },
                )
            )
        self.layer.add_entity(
            EntityRecord(
                resource_id="ent-logistics-scope",
                topic_id="top-logistics",
                name="Logistics scope",
                description="Container topic for sites and deliveries",
                properties={"scope_note": "Sites and delivery schedules roll up here."},
            )
        )

    # -- identity defects (9 and 10) -------------------------------------------------------------

    def _plant_identity_defects(self) -> None:
        """Duplicate entities with name variants — 5% of parties for cement (D-11)."""

        rng = self.streams.get("entity:duplicates")
        candidates = [
            entity
            for entity in list(self.layer.entities)
            if entity.topic_id in {"top-suppliers", "top-client", "top-employees"}
        ]
        duplicated = 0
        for entity in candidates:
            if not self.noise.wants_duplicate(entity.resource_id):
                continue
            duplicated += 1
            variant_name = self.noise.name_variant(rng, entity.name)
            duplicate_id = f"{entity.resource_id}-dup{duplicated:03d}"
            properties = dict(entity.properties)
            for key in ("supplier_name", "client_name", "full_name"):
                if key in properties and properties[key]:
                    properties[key] = variant_name
            # a duplicate created by a different system keeps its own identifiers
            for key in ("supplier_code", "account_reference", "employee_number"):
                if key in properties and properties[key]:
                    properties[key] = f"{properties[key]}-B"
            self.layer.add_entity(
                EntityRecord(
                    resource_id=duplicate_id,
                    topic_id=entity.topic_id,
                    name=variant_name,
                    description=entity.description,
                    properties=properties,
                )
            )
            self.sealed.add(
                LatentRelationship(
                    duplicate_id,
                    entity.resource_id,
                    "same_party_as",
                    ["duplicate record created in a second system"],
                )
            )
        self.manifest.add_count("duplicate_entities", duplicated)

    # -- source systems --------------------------------------------------------------------------

    def _writer(self, schema: str, table: str, columns: list[str]) -> TableWriter:
        writer = TableWriter(self.root, schema, table, columns)
        self._writers.append(writer)
        return writer

    def _build_sources(self) -> None:
        self._source_assets()
        self._source_sensors_and_readings()
        self._source_scale()
        self._source_fleet_and_gps()
        self._source_hr()
        self._source_kiln()
        self._source_maint()
        self._source_supply()
        self._source_quality()
        self._source_finance()

    def _source_assets(self) -> None:
        fmt = FORMATS["source_assets"]
        rng = self.streams.get("source:assets")
        machine_writer = self._writer(
            "source_assets",
            "as_machine",
            [
                "asset_id",
                "asset_label",
                "machine_type",
                "manufacturer",
                "model_number",
                "area_code",
                "commissioned_on",
                "rated_capacity_tph",
                "power_rating_kw",
                "status",
                "building_code",
                "run_date",
            ],
        )
        rows = len(self.machines)
        for machine in self.machines:
            entity = self._entity(machine["id"])
            record_id = machine["id"]
            label = self.noise.maybe_format_anomaly(
                machine["name"], "as_machine", record_id, "asset_label", rows
            )
            building_code = (
                machine["building"].replace("ent-", "B-").upper() if machine["building"] else None
            )
            building_code = self.noise.maybe_dangling_fk(
                building_code,
                "as_machine",
                record_id,
                "building_code",
                rows,
                [item["id"].replace("ent-", "B-").upper() for item in self.buildings],
            )
            status = entity.properties["status"]
            if self.noise.is_stale("as_machine", record_id, rows):
                status = "running"
            machine_writer.write(
                [
                    machine["id"].replace("ent-", "").upper(),
                    label,
                    machine["type"],
                    entity.properties["manufacturer"],
                    entity.properties["model_number"],
                    entity.properties["area_code"],
                    fmt.format_date(entity.properties["commissioned_on"]),
                    fmt.format_amount(entity.properties["rated_capacity_tph"], 1),
                    fmt.format_amount(entity.properties["power_rating_kw"], 1),
                    status,
                    building_code,
                    AS_OF.isoformat(),
                ]
            )
        building_writer = self._writer(
            "source_assets",
            "as_building",
            [
                "building_code",
                "building_name",
                "building_type",
                "floor_area_m2",
                "built_year",
                "area_code",
                "run_date",
            ],
        )
        for building in self.buildings:
            entity = self._entity(building["id"])
            building_writer.write(
                [
                    building["id"].replace("ent-", "B-").upper(),
                    building["name"],
                    entity.properties["building_type"],
                    fmt.format_amount(entity.properties["floor_area_m2"], 1),
                    entity.properties["built_year"],
                    entity.properties["area_code"],
                    AS_OF.isoformat(),
                ]
            )
        transfer_writer = self._writer(
            "source_assets",
            "as_asset_transfer",
            ["transfer_id", "asset_id", "from_area", "to_area", "transferred_on", "run_date"],
        )
        for index in range(self.n(240)):
            machine = rng.choice(self.machines)
            moved = random_date(rng)
            transfer_writer.write(
                [
                    f"TR-{index + 1:05d}",
                    machine["id"].replace("ent-", "").upper(),
                    rng.choice(AREAS),
                    rng.choice(AREAS),
                    fmt.format_date(moved),
                    moved.isoformat(),
                ]
            )

    def _source_sensors_and_readings(self) -> None:
        fmt = FORMATS["source_sensors"]
        rng = self.streams.get("source:sensors")
        sensor_writer = self._writer(
            "source_sensors",
            "sn_sensor",
            [
                "sensor_id",
                "sensor_tag",
                "sensor_type",
                "measurement",
                "unit",
                "attached_asset_label",
                "installed_on",
                "sample_interval_minutes",
                "status",
                "run_date",
            ],
        )
        rows = len(self.sensors)
        for sensor in self.sensors:
            entity = self._entity(sensor["id"])
            label = self.noise.maybe_missing(
                entity.properties["attached_asset_label"],
                "sn_sensor",
                sensor["id"],
                "attached_asset_label",
                rows,
            )
            sensor_writer.write(
                [
                    sensor["id"].replace("ent-", "").upper(),
                    sensor["tag"],
                    sensor["kind"],
                    sensor["measurement"],
                    sensor["unit"],
                    label,
                    fmt.format_date(entity.properties["installed_on"]),
                    sensor["interval"],
                    sensor["status"],
                    AS_OF.isoformat(),
                ]
            )

        # telemetry: hourly for a core subset over the full window, with faults and gaps
        reading_writer = self._writer(
            "source_sensors",
            "sn_reading",
            ["reading_id", "sensor_id", "run_ts", "run_date", "value", "unit", "quality_flag"],
        )
        fault_writer = self._writer(
            "source_sensors",
            "sn_fault",
            [
                "fault_id",
                "sensor_id",
                "started_on",
                "ended_on",
                "fault_type",
                "reported_by",
                "run_date",
            ],
        )
        core = self.sensors[: self.n(60)]
        fault_index = 0
        reading_index = 0
        for sensor in core:
            # each sensor gets a handful of breakdown windows (D-13 hardware breakdown)
            outages: list[tuple[date, date, str]] = []
            for _ in range(rng.randrange(0, 5)):
                start = random_date(rng)
                outages.append(
                    (
                        start,
                        start + timedelta(days=rng.randrange(0, 4)),
                        rng.choice(("flatline", "dropout", "spike")),
                    )
                )
            baseline = rng.uniform(sensor["low"], sensor["high"])
            drift = rng.uniform(-0.02, 0.02)
            for day_index, day in enumerate(daterange()):
                outage = next((item for item in outages if item[0] <= day <= item[1]), None)
                for hour in range(0, 24, max(1, 24 // self.n(24) or 1)):
                    value = (
                        baseline
                        + drift * day_index
                        + rng.gauss(0, (sensor["high"] - sensor["low"]) * 0.03)
                    )
                    quality = "good"
                    if outage is not None:
                        if outage[2] == "dropout":
                            continue  # the gap itself is the evidence
                        if outage[2] == "flatline":
                            value = baseline
                            quality = "suspect"
                        else:
                            value = sensor["high"] * rng.uniform(1.4, 2.2)
                            quality = "bad"
                    reading_index += 1
                    reading_writer.write(
                        [
                            reading_index,
                            sensor["id"].replace("ent-", "").upper(),
                            f"{day.isoformat()}T{hour:02d}:00:00",
                            day.isoformat(),
                            round(max(sensor["low"] - 5, min(value, sensor["high"] * 2.5)), 3),
                            sensor["unit"],
                            quality,
                        ]
                    )
            for start, end, kind in outages:
                fault_index += 1
                # ~30% of real outages were never logged as a fault at all
                if rng.random() < 0.3:
                    continue
                reporter = rng.choice(self.employees)
                fault_writer.write(
                    [
                        f"F-{fault_index:05d}",
                        sensor["id"].replace("ent-", "").upper(),
                        fmt.format_date(start),
                        fmt.format_date(end),
                        kind,
                        reporter["number"],
                        end.isoformat(),
                    ]
                )

    def _source_scale(self) -> None:
        fmt = FORMATS["source_scale"]
        rng = self.streams.get("source:scale")
        ticket_writer = self._writer(
            "source_scale",
            "wb_ticket",
            [
                "ticket_id",
                "scale_ref",
                "vehicle_plate",
                "fleet_number",
                "driver_name",
                "batch_ref",
                "site_ref",
                "gross_weight_kg",
                "tare_weight_kg",
                "net_weight_tonnes",
                "manual_entry_flag",
                "entered_by",
                "run_ts",
                "run_date",
            ],
        )
        drivers = [item for item in self.employees if item["title"] == "Driver"] or self.employees
        trucks = [
            item for item in self.vehicles if item["type"] in {"bulk", "flatbed", "tipper"}
        ] or self.vehicles
        total = self.n(93_000)
        rows = total
        # A batch of cement goes to a handful of destinations, not to every site on the books;
        # a truck works a territory rather than the whole county. Without these the evidence
        # implies a near-complete bipartite graph and the relationship density explodes.
        batch_sites = (
            {
                item["id"]: rng.sample(self.sites, min(len(self.sites), rng.randrange(1, 4)))
                for item in self.batches
            }
            if self.sites
            else {}
        )
        # a batch leaves through one or two weighbridges, not all of them
        batch_scales = {
            item["id"]: rng.sample(self.scales, min(len(self.scales), rng.randrange(1, 3)))
            for item in self.batches
        }
        # and the driver on the ticket is one of the truck's usual drivers
        truck_drivers = {
            item["id"]: rng.sample(drivers, min(len(drivers), rng.randrange(1, 4)))
            for item in trucks
        }
        for index in range(1, total + 1):
            day = random_date(rng)
            truck = rng.choice(trucks)
            driver = rng.choice(truck_drivers[truck["id"]])
            batch = rng.choice(self.batches) if self.batches else None
            site = rng.choice(batch_sites[batch["id"]]) if batch and batch_sites else None
            scale = rng.choice(batch_scales[batch["id"]]) if batch else rng.choice(self.scales)
            entity = self._entity(truck["id"])
            tare = round(rng.uniform(7_500, 16_000), 0)
            net = round(rng.uniform(6.0, 32.0) + scale["drift"], 3)
            manual = False
            entered_by = None
            record_id = f"WT-{index:07d}"
            # D-13: weighing inaccurate or missing, re-keyed by hand with a flag
            if rng.random() < 0.03:
                manual = True
                entered_by = driver["number"]
                if rng.random() < 0.4:
                    net = None
                else:
                    net = round(net * rng.uniform(0.88, 1.12), 3)
            net = self.noise.maybe_plausible_wrong(
                net, "wb_ticket", record_id, "net_weight_tonnes", rows
            )
            gross = None if net is None else round(tare + net * 1000, 0)
            ticket_writer.write(
                [
                    record_id,
                    scale["ref"],
                    entity.properties["registration_plate"],
                    truck["id"].replace("ent-", "").upper(),
                    fmt.format_name(driver["given"], driver["surname"]),
                    batch["ref"] if batch else None,
                    site["id"] if site else None,
                    None if gross is None else int(gross),
                    int(tare),
                    "" if net is None else net,
                    "Y" if manual else "N",
                    entered_by,
                    f"{day.isoformat()}T{rng.randrange(5, 20):02d}:{rng.randrange(60):02d}:00",
                    day.isoformat(),
                ]
            )
            if batch and site:
                self.sealed.add(
                    LatentRelationship(
                        batch["id"],
                        site["id"],
                        "delivered_to",
                        ["source_scale.wb_ticket"],
                    )
                )
            if batch:
                self.sealed.add(
                    LatentRelationship(
                        scale["id"],
                        batch["id"],
                        "weighed_batch",
                        ["source_scale.wb_ticket"],
                    )
                )
            self.sealed.add(
                LatentRelationship(
                    driver["id"],
                    truck["id"],
                    "drove",
                    ["source_scale.wb_ticket.driver_name"],
                )
            )
        calibration_writer = self._writer(
            "source_scale",
            "wb_calibration",
            [
                "calibration_id",
                "scale_ref",
                "calibrated_on",
                "certificate_ref",
                "deviation_pct",
                "technician_name",
                "run_date",
            ],
        )
        for index, scale in enumerate(self.scales, start=1):
            for offset in range(self.n(4)):
                day = random_date(rng, date(2024, 8, 1), HISTORY_END)
                technician = rng.choice(self.employees)
                calibration_writer.write(
                    [
                        f"CB-{index:03d}-{offset:02d}",
                        scale["ref"],
                        fmt.format_date(day),
                        f"CAL-{day.year}-{index:03d}",
                        round(scale["drift"] * rng.uniform(0.6, 1.4), 3),
                        fmt.format_name(technician["given"], technician["surname"]),
                        day.isoformat(),
                    ]
                )

    def _source_fleet_and_gps(self) -> None:
        fmt = FORMATS["source_fleet"]
        rng = self.streams.get("source:fleet")
        vehicle_writer = self._writer(
            "source_fleet",
            "fl_vehicle",
            [
                "vehicle_id",
                "fleet_number",
                "registration_plate",
                "make_model",
                "capacity_tonnes",
                "acquired_on",
                "odometer_km",
                "status",
                "depot_building_code",
                "run_date",
            ],
        )
        rows = len(self.vehicles)
        for vehicle in self.vehicles:
            entity = self._entity(vehicle["id"])
            plate = self.noise.maybe_format_anomaly(
                entity.properties["registration_plate"],
                "fl_vehicle",
                vehicle["id"],
                "registration_plate",
                rows,
            )
            depot = rng.choice(self.buildings)
            vehicle_writer.write(
                [
                    vehicle["id"].replace("ent-", "").upper(),
                    entity.properties["fleet_number"],
                    plate,
                    entity.properties["make_model"],
                    fmt.format_amount(entity.properties["capacity_tonnes"], 1),
                    fmt.format_date(entity.properties["acquired_on"]),
                    entity.properties["odometer_km"],
                    entity.properties["status"],
                    depot["id"].replace("ent-", "B-").upper(),
                    AS_OF.isoformat(),
                ]
            )
            self.sealed.add(
                LatentRelationship(
                    vehicle["id"],
                    depot["id"],
                    "based_at",
                    ["source_fleet.fl_vehicle.depot_building_code"],
                )
            )
        assignment_writer = self._writer(
            "source_fleet",
            "fl_assignment",
            [
                "assignment_id",
                "vehicle_id",
                "driver_employee_number",
                "valid_from",
                "valid_to",
                "run_date",
            ],
        )
        drivers = [item for item in self.employees if item["title"] == "Driver"] or self.employees
        # a driver does not drive the whole fleet: each has a small set of usual vehicles
        affinity = {
            driver["id"]: rng.sample(self.vehicles, min(len(self.vehicles), rng.randrange(1, 5)))
            for driver in drivers
        }
        for index in range(1, self.n(2_400) + 1):
            driver = rng.choice(drivers)
            vehicle = rng.choice(affinity[driver["id"]])
            start = random_date(rng)
            assignment_writer.write(
                [
                    f"AS-{index:06d}",
                    vehicle["id"].replace("ent-", "").upper(),
                    driver["number"],
                    fmt.format_date(start),
                    fmt.format_date(start + timedelta(days=rng.randrange(1, 60))),
                    start.isoformat(),
                ]
            )
            self.sealed.add(
                LatentRelationship(
                    driver["id"],
                    vehicle["id"],
                    "drove",
                    ["source_fleet.fl_assignment"],
                )
            )
        service_writer = self._writer(
            "source_fleet",
            "fl_service_record",
            [
                "service_id",
                "vehicle_id",
                "serviced_on",
                "service_type",
                "cost_amount",
                "workshop_note",
                "run_date",
            ],
        )
        service_rows = self.n(1_800)
        vehicle_pool = [item["id"].replace("ent-", "").upper() for item in self.vehicles]
        for index in range(1, service_rows + 1):
            vehicle = rng.choice(self.vehicles)
            day = random_date(rng)
            record_id = f"SV-{index:06d}"
            self._emit(
                service_writer,
                record_id,
                service_rows,
                {
                    "service_id": record_id,
                    "vehicle_id": vehicle["id"].replace("ent-", "").upper(),
                    "serviced_on": fmt.format_date(day),
                    "service_type": rng.choice(
                        ("oil change", "brake pads", "tyres", "gearbox", "annual test")
                    ),
                    "cost_amount": round(rng.uniform(120, 8_400), 2),
                    "workshop_note": rng.choice(
                        (
                            "",
                            "",
                            "Driver reported vibration at speed.",
                            "Rear axle seal replaced under warranty.",
                        )
                    ),
                    "run_date": day.isoformat(),
                },
                {
                    "cost_amount": "amount",
                    "service_type": "text",
                    "workshop_note": "text",
                    "vehicle_id": "fk",
                },
                {"vehicle_id": vehicle_pool},
            )
        self._source_gps()

    def _source_gps(self) -> None:
        rng = self.streams.get("source:gps")
        trip_writer = self._writer(
            "source_gps",
            "gps_trip",
            [
                "trip_id",
                "vehicle_id",
                "started_ts",
                "ended_ts",
                "distance_km",
                "origin_label",
                "destination_label",
                "destination_lat",
                "destination_lon",
                "run_date",
            ],
        )
        ping_writer = self._writer(
            "source_gps",
            "gps_ping",
            [
                "ping_id",
                "trip_id",
                "vehicle_id",
                "run_ts",
                "run_date",
                "latitude",
                "longitude",
                "speed_kph",
                "heading_deg",
            ],
        )
        trucks = [
            item for item in self.vehicles if item["type"] in {"bulk", "flatbed", "tipper"}
        ] or self.vehicles
        territory = (
            {
                item["id"]: rng.sample(self.sites, min(len(self.sites), rng.randrange(6, 15)))
                for item in trucks
            }
            if self.sites
            else {}
        )
        plant_lat, plant_lon = 51.2043, -0.3178
        trip_index = 0
        ping_index = 0
        target_trips = self.n(24_000)
        pings_per_trip = max(2, self.n(62))
        while trip_index < target_trips:
            trip_index += 1
            truck = rng.choice(trucks)
            site = rng.choice(territory[truck["id"]]) if territory else None
            day = random_date(rng)
            start_hour = rng.randrange(4, 18)
            trip_id = f"TP-{trip_index:07d}"
            destination_lat = site["lat"] if site else plant_lat + rng.uniform(-0.5, 0.5)
            destination_lon = site["lon"] if site else plant_lon + rng.uniform(-0.5, 0.5)
            trip_writer.write(
                [
                    trip_id,
                    truck["id"].replace("ent-", "").upper(),
                    f"{day.isoformat()}T{start_hour:02d}:00:00",
                    f"{day.isoformat()}T{min(23, start_hour + rng.randrange(1, 5)):02d}:30:00",
                    round(rng.uniform(4, 180), 1),
                    "PLANT",
                    site["id"] if site else "UNKNOWN",
                    round(destination_lat, 6),
                    round(destination_lon, 6),
                    day.isoformat(),
                ]
            )
            if site is not None:
                self.sealed.add(
                    LatentRelationship(
                        truck["id"],
                        site["id"],
                        "served_site",
                        ["source_gps.gps_trip"],
                    )
                )
            stale_fix: tuple[float, float] | None = None
            for step in range(pings_per_trip):
                progress = step / max(1, pings_per_trip - 1)
                latitude = plant_lat + (destination_lat - plant_lat) * progress
                longitude = plant_lon + (destination_lon - plant_lon) * progress
                # D-13: GPS latency and inconsistent coordinates
                roll = rng.random()
                if roll < 0.02:
                    continue  # tunnel / yard dropout
                if roll < 0.05 and stale_fix is not None:
                    latitude, longitude = stale_fix  # repeated stale fix
                elif roll < 0.08:
                    latitude += rng.uniform(-0.08, 0.08)
                    longitude += rng.uniform(-0.08, 0.08)  # off-route jump
                stale_fix = (latitude, longitude)
                # timestamps drift up to 90 s from the true fix
                minute = int(progress * 240) + rng.randrange(0, 2)
                drift_seconds = rng.randrange(0, 91)
                hour = start_hour + minute // 60
                if hour > 23:
                    break
                ping_index += 1
                ping_writer.write(
                    [
                        ping_index,
                        trip_id,
                        truck["id"].replace("ent-", "").upper(),
                        f"{day.isoformat()}T{hour:02d}:{minute % 60:02d}:{drift_seconds:02d}",
                        day.isoformat(),
                        round(latitude, 6),
                        round(longitude, 6),
                        round(rng.uniform(0, 92), 1),
                        rng.randrange(0, 360),
                    ]
                )

    def _source_hr(self) -> None:
        fmt = FORMATS["source_hr"]
        rng = self.streams.get("source:hr")
        employee_writer = self._writer(
            "source_hr",
            "hr_employee",
            [
                "employee_number",
                "employee_name",
                "job_title",
                "department",
                "hired_on",
                "terminated_on",
                "employment_status",
                "manager_employee_number",
                "run_date",
            ],
        )
        rows = len(self.employees)
        for employee in self.employees:
            entity = self._entity(employee["id"])
            status = entity.properties["employment_status"]
            terminated = entity.properties["terminated_on"]
            if status == "left" and self.noise.is_stale("hr_employee", employee["id"], rows):
                status, terminated = "active", None  # leaver still on the roster
            manager = self.noise.maybe_dangling_fk(
                entity.properties["manager_employee_number"],
                "hr_employee",
                employee["id"],
                "manager_employee_number",
                rows,
                [item["number"] for item in self.employees],
            )
            employee_writer.write(
                [
                    employee["number"],
                    fmt.format_name(employee["given"], employee["surname"]),
                    entity.properties["job_title"],
                    employee["department"],
                    fmt.format_date(entity.properties["hired_on"]),
                    fmt.format_date(terminated),
                    status,
                    manager,
                    AS_OF.isoformat(),
                ]
            )
        roster_writer = self._writer(
            "source_hr",
            "hr_shift_roster",
            [
                "roster_id",
                "employee_number",
                "shift_date",
                "shift_pattern",
                "area_code",
                "asset_label",
                "run_date",
            ],
        )
        operators = [
            item for item in self.employees if "Operator" in item["title"]
        ] or self.employees
        machines = [
            item for item in self.machines if item["type"] in {"kiln", "mill"}
        ] or self.machines
        # operators are trained on a couple of lines, not on everything
        trained_on = {
            operator["id"]: rng.sample(machines, min(len(machines), rng.randrange(1, 4)))
            for operator in operators
        }
        index = 0
        for day in business_days():
            for _ in range(max(1, self.n(29) // 20)):
                index += 1
                employee = rng.choice(operators)
                machine = rng.choice(trained_on[employee["id"]])
                roster_writer.write(
                    [
                        f"RS-{index:07d}",
                        employee["number"],
                        fmt.format_date(day),
                        employee["shift"],
                        machine["area"],
                        self._asset_label_variant(rng, machine["name"]),
                        day.isoformat(),
                    ]
                )
                self.sealed.add(
                    LatentRelationship(
                        employee["id"],
                        machine["id"],
                        "operates",
                        ["source_hr.hr_shift_roster", "source_kiln.kl_run_log"],
                    )
                )
        assignment_writer = self._writer(
            "source_hr",
            "hr_assignment",
            [
                "assignment_id",
                "employee_number",
                "building_code",
                "area_code",
                "valid_from",
                "run_date",
            ],
        )
        for position, employee in enumerate(self.employees, start=1):
            building = rng.choice(self.buildings)
            start = random_date(rng, date(2020, 1, 1), HISTORY_END)
            assignment_writer.write(
                [
                    f"HA-{position:05d}",
                    employee["number"],
                    building["id"].replace("ent-", "B-").upper(),
                    building["area"],
                    fmt.format_date(start),
                    start.isoformat(),
                ]
            )
            self.sealed.add(
                LatentRelationship(
                    employee["id"],
                    building["id"],
                    "works_at",
                    ["source_hr.hr_assignment"],
                )
            )

        absence_writer = self._writer(
            "source_hr",
            "hr_absence",
            [
                "absence_id",
                "employee_number",
                "absent_from",
                "absent_to",
                "absence_type",
                "approved_by",
                "run_date",
            ],
        )
        absence_rows = self.n(2_600)
        employee_pool = [item["number"] for item in self.employees]
        for index in range(1, absence_rows + 1):
            employee = rng.choice(self.employees)
            start = random_date(rng)
            record_id = f"AB-{index:06d}"
            self._emit(
                absence_writer,
                record_id,
                absence_rows,
                {
                    "absence_id": record_id,
                    "employee_number": employee["number"],
                    "absent_from": fmt.format_date(start),
                    "absent_to": fmt.format_date(start + timedelta(days=rng.randrange(1, 12))),
                    "absence_type": rng.choice(
                        ("annual leave", "sickness", "training", "unpaid", "compassionate")
                    ),
                    "approved_by": rng.choice(self.employees)["number"],
                    "run_date": start.isoformat(),
                },
                {"absence_type": "text", "approved_by": "fk", "employee_number": "fk"},
                {"approved_by": employee_pool, "employee_number": employee_pool},
            )

    def _source_kiln(self) -> None:
        rng = self.streams.get("source:kiln")
        run_writer = self._writer(
            "source_kiln",
            "kl_run_log",
            [
                "run_id",
                "line_label",
                "run_date",
                "run_ts",
                "shift",
                "feed_rate_tph",
                "fuel_rate_tph",
                "kiln_speed_rpm",
                "batch_ref",
                "operator_initials",
            ],
        )
        stoppage_writer = self._writer(
            "source_kiln",
            "kl_stoppage",
            [
                "stoppage_id",
                "line_label",
                "started_ts",
                "ended_ts",
                "reason_code",
                "reason_text",
                "run_date",
            ],
        )
        kilns = [item for item in self.machines if item["type"] == "kiln"] or self.machines[:2]
        operators = [
            item for item in self.employees if "Operator" in item["title"]
        ] or self.employees
        run_index = 0
        stoppage_index = 0
        for day in daterange():
            for kiln in kilns:
                for shift in ("A", "B", "C"):
                    run_index += 1
                    batch = (
                        rng.choice(self.batches) if self.batches and rng.random() < 0.4 else None
                    )
                    operator = rng.choice(operators)
                    run_writer.write(
                        [
                            f"RN-{run_index:07d}",
                            self._asset_label_variant(rng, kiln["name"]),
                            day.isoformat(),
                            f"{day.isoformat()}T{'0614'[0:2]}:00:00",
                            shift,
                            round(rng.uniform(120, 380), 1),
                            round(rng.uniform(6, 24), 2),
                            round(rng.uniform(2.4, 4.6), 2),
                            batch["ref"] if batch else None,
                            f"{operator['given'][0]}.{operator['surname'][0]}",
                        ]
                    )
            if rng.random() < 0.12:
                stoppage_index += 1
                kiln = rng.choice(kilns)
                stoppage_writer.write(
                    [
                        f"ST-{stoppage_index:05d}",
                        self._asset_label_variant(rng, kiln["name"]),
                        f"{day.isoformat()}T{rng.randrange(24):02d}:00:00",
                        f"{day.isoformat()}T{rng.randrange(24):02d}:45:00",
                        rng.choice(("MECH", "ELEC", "PROC", "FEED", "PLAN")),
                        rng.choice(
                            (
                                "Preheater blockage cleared with air cannon.",
                                "ID fan bearing temperature high; shut down for inspection.",
                                "Raw meal feed interrupted - silo B empty.",
                                "Planned refractory inspection.",
                                "Cooler grate plate replaced.",
                            )
                        ),
                        day.isoformat(),
                    ]
                )
        # Shift handovers carry facts that appear in no column (defect 7 / D-09). The rows are
        # written later, in _build_documents, so each row can point at the document it came from.
        self._handover_writer = self._writer(
            "source_kiln",
            "kl_shift_handover",
            [
                "handover_id",
                "run_date",
                "shift",
                "line_label",
                "author_initials",
                "note_text",
                "document_key",
            ],
        )

    def _source_maint(self) -> None:
        fmt = FORMATS["source_maint"]
        rng = self.streams.get("source:maint")
        order_writer = self._writer(
            "source_maint",
            "mt_work_order",
            [
                "work_order_id",
                "asset_reference",
                "raised_on",
                "completed_on",
                "order_type",
                "priority",
                "technician_employee_number",
                "labour_hours",
                "status",
                "cost_centre",
                "run_date",
            ],
        )
        rows = self.n(9_000)
        technicians = [
            item for item in self.employees if item["department"] == "Maintenance"
        ] or self.employees
        # each technician looks after a handful of machines, not the whole plant
        covers = {
            item["id"]: rng.sample(self.machines, min(len(self.machines), rng.randrange(3, 9)))
            for item in technicians
        }
        for index in range(1, rows + 1):
            technician = rng.choice(technicians)
            machine = rng.choice(covers[technician["id"]])
            raised = random_date(rng)
            record_id = f"WO-{index:06d}"
            asset_reference = self.noise.maybe_missing(
                self._asset_label_variant(rng, machine["name"]),
                "mt_work_order",
                record_id,
                "asset_reference",
                rows,
            )
            order_writer.write(
                [
                    record_id,
                    asset_reference,
                    fmt.format_date(raised),
                    fmt.format_date(raised + timedelta(days=rng.randrange(0, 20))),
                    rng.choice(("corrective", "preventive", "inspection", "breakdown")),
                    rng.choice(("P1", "P2", "P3", "P4")),
                    technician["number"],
                    round(rng.uniform(0.5, 46.0), 1),
                    rng.choice(("closed", "closed", "closed", "open", "cancelled")),
                    rng.choice(("CC-1000", "CC-2000", "CC-3000", "CC-7000")),
                    raised.isoformat(),
                ]
            )
            # NOTE: the work-order row id is not an entity resource id, so the work order is
            # never an endpoint. What the row *does* attest is which technician worked on which
            # machine — both of which are entities.
            self.sealed.add(
                LatentRelationship(
                    technician["id"],
                    machine["id"],
                    "serviced",
                    ["source_maint.mt_work_order"],
                )
            )
        schedule_writer = self._writer(
            "source_maint",
            "mt_schedule",
            [
                "schedule_id",
                "asset_reference",
                "maintenance_type",
                "interval_days",
                "last_performed_on",
                "next_due_on",
                "responsible_employee_number",
                "run_date",
            ],
        )
        for item in self.maintenance:
            entity = self._entity(item["id"])
            schedule_writer.write(
                [
                    entity.properties["schedule_reference"],
                    entity.properties["asset_reference"],
                    entity.properties["maintenance_type"],
                    entity.properties["interval_days"],
                    fmt.format_date(entity.properties["last_performed_on"]),
                    fmt.format_date(entity.properties["next_due_on"]),
                    entity.properties["responsible_employee_number"],
                    AS_OF.isoformat(),
                ]
            )
        part_writer = self._writer(
            "source_maint",
            "mt_part_usage",
            [
                "usage_id",
                "work_order_id",
                "part_code",
                "part_description",
                "quantity",
                "supplier_code",
                "unit_cost",
                "run_date",
            ],
        )
        for index in range(1, self.n(14_000) + 1):
            supplier = rng.choice(self.suppliers)
            day = random_date(rng)
            part_writer.write(
                [
                    f"PU-{index:06d}",
                    f"WO-{rng.randrange(1, max(2, rows)):06d}",
                    f"P-{rng.randrange(1000, 9999)}",
                    rng.choice(("bearing", "grate plate", "liner", "belt", "seal", "filter bag")),
                    rng.randrange(1, 40),
                    supplier["code"],
                    fmt.format_amount(round(rng.uniform(8, 3_200), 2)),
                    day.isoformat(),
                ]
            )

    def _source_supply(self) -> None:
        fmt = FORMATS["source_supply"]
        rng = self.streams.get("source:supply")
        supplier_writer = self._writer(
            "source_supply",
            "sp_supplier",
            [
                "supplier_code",
                "supplier_name",
                "trading_name",
                "material",
                "country",
                "payment_terms_days",
                "contact_name",
                "contact_phone",
                "run_date",
            ],
        )
        rows = len(self.suppliers)
        for supplier in self.suppliers:
            entity = self._entity(supplier["id"])
            name = self.noise.conflicting(
                supplier["name"], "sp_supplier", supplier["id"], "supplier_name", rows, "name"
            )
            supplier_writer.write(
                [
                    supplier["code"],
                    name,
                    entity.properties["trading_name"],
                    supplier["material"],
                    entity.properties["country"],
                    entity.properties["payment_terms_days"],
                    entity.properties["contact_name"],
                    entity.properties["contact_phone"],
                    AS_OF.isoformat(),
                ]
            )
        order_writer = self._writer(
            "source_supply",
            "sp_purchase_order",
            [
                "po_number",
                "supplier_code",
                "ordered_on",
                "material",
                "quantity_tonnes",
                "unit_price",
                "currency",
                "status",
                "run_date",
            ],
        )
        receipt_writer = self._writer(
            "source_supply",
            "sp_delivery_receipt",
            [
                "receipt_id",
                "po_number",
                "supplier_code",
                "received_on",
                "quantity_tonnes",
                "batch_ref",
                "received_by",
                "run_date",
            ],
        )
        order_rows = self.n(4_200)
        supplier_pool = [item["code"] for item in self.suppliers]
        for index in range(1, order_rows + 1):
            supplier = rng.choice(self.suppliers)
            day = random_date(rng)
            po_number = f"PO-{day.year}-{index:05d}"
            self._emit(
                order_writer,
                po_number,
                order_rows,
                {
                    "po_number": po_number,
                    "supplier_code": supplier["code"],
                    "ordered_on": fmt.format_date(day),
                    "material": supplier["material"],
                    "quantity_tonnes": round(rng.uniform(20, 1_800), 2),
                    "unit_price": round(rng.uniform(12, 260), 2),
                    "currency": "GBP",
                    "status": rng.choice(("open", "received", "closed", "cancelled")),
                    "run_date": day.isoformat(),
                },
                {
                    "quantity_tonnes": "amount",
                    "unit_price": "amount",
                    "material": "text",
                    "supplier_code": "fk",
                },
                {"supplier_code": supplier_pool},
            )
            if rng.random() < 0.85:
                batch = rng.choice(self.batches) if self.batches else None
                receiver = rng.choice(self.employees)
                receipt_writer.write(
                    [
                        f"RC-{index:06d}",
                        po_number,
                        supplier["code"],
                        fmt.format_date(day + timedelta(days=rng.randrange(0, 14))),
                        fmt.format_amount(round(rng.uniform(18, 1_750), 2)),
                        batch["ref"] if batch else None,
                        receiver["number"],
                        day.isoformat(),
                    ]
                )

    def _source_quality(self) -> None:
        fmt = FORMATS["source_quality"]
        rng = self.streams.get("source:quality")
        batch_writer = self._writer(
            "source_quality",
            "qc_batch",
            [
                "batch_ref",
                "product_grade",
                "produced_on",
                "quantity_tonnes",
                "source_line",
                "clinker_factor",
                "qc_status",
                "run_date",
            ],
        )
        rows = len(self.batches)
        for batch in self.batches:
            entity = self._entity(batch["id"])
            line = self.noise.maybe_missing(
                entity.properties["source_line"], "qc_batch", batch["id"], "source_line", rows
            )
            batch_writer.write(
                [
                    batch["ref"],
                    entity.properties["product_grade"],
                    fmt.format_date(entity.properties["produced_on"]),
                    fmt.format_amount(entity.properties["quantity_tonnes"]),
                    line,
                    entity.properties["clinker_factor"],
                    batch["qc"],
                    AS_OF.isoformat(),
                ]
            )
        result_writer = self._writer(
            "source_quality",
            "qc_test_result",
            [
                "result_id",
                "batch_ref",
                "test_code",
                "tested_on",
                "value",
                "unit",
                "pass_fail",
                "analyst_employee_number",
                "run_date",
            ],
        )
        analysts = [
            item for item in self.employees if item["department"] == "Quality"
        ] or self.employees
        index = 0
        for batch in self.batches:
            for test_code, unit, low, high in (
                ("C3S", "%", 45.0, 68.0),
                ("BLAINE", "cm2/g", 2800.0, 4600.0),
                ("SO3", "%", 1.8, 3.6),
                ("STR28", "MPa", 28.0, 62.0),
                ("LOI", "%", 0.6, 4.2),
            ):
                index += 1
                analyst = rng.choice(analysts)
                value = round(rng.uniform(low, high), 2)
                record_id = f"QR-{index:07d}"
                self._emit(
                    result_writer,
                    record_id,
                    max(1, len(self.batches) * 5),
                    {
                        "result_id": record_id,
                        "batch_ref": batch["ref"],
                        "test_code": test_code,
                        "tested_on": fmt.format_date(
                            batch["produced"] + timedelta(days=rng.randrange(1, 30))
                        ),
                        "value": value,
                        "unit": unit,
                        "pass_fail": "PASS" if rng.random() < 0.93 else "FAIL",
                        "analyst_employee_number": analyst["number"],
                        "run_date": batch["produced"].isoformat(),
                    },
                    {"value": "amount", "pass_fail": "text", "analyst_employee_number": "fk"},
                    {"analyst_employee_number": [i["number"] for i in self.employees]},
                )

    def _source_finance(self) -> None:
        fmt = FORMATS["source_finance"]
        rng = self.streams.get("source:finance")
        centre_writer = self._writer(
            "source_finance",
            "fi_cost_centre",
            [
                "cost_centre_code",
                "account_name",
                "account_type",
                "owner_department",
                "annual_budget",
                "run_date",
            ],
        )
        for index in range(1, 9):
            entity = self._entity(f"ent-cc-{index:02d}")
            centre_writer.write(
                [
                    entity.properties["cost_centre_code"],
                    entity.properties["account_name"],
                    entity.properties["account_type"],
                    entity.properties["owner_department"],
                    fmt.format_amount(entity.properties["annual_budget"]),
                    AS_OF.isoformat(),
                ]
            )
        journal_writer = self._writer(
            "source_finance",
            "fi_journal_entry",
            [
                "journal_id",
                "run_date",
                "cost_centre_code",
                "reference",
                "description",
                "debit_amount",
                "credit_amount",
                "currency",
            ],
        )
        journal_rows = self.n(28_000)
        for index in range(1, journal_rows + 1):
            day = random_date(rng)
            record_id = f"JE-{index:07d}"
            self._emit(
                journal_writer,
                record_id,
                journal_rows,
                {
                    "journal_id": record_id,
                    "run_date": day.isoformat(),
                    "cost_centre_code": rng.choice(
                        (
                            "CC-1000",
                            "CC-2000",
                            "CC-3000",
                            "CC-4000",
                            "CC-5000",
                            "CC-6000",
                            "CC-7000",
                            "CC-8000",
                        )
                    ),
                    "reference": f"WO-{rng.randrange(1, 9000):06d}"
                    if rng.random() < 0.4
                    else f"PO-{day.year}-{rng.randrange(1, 4200):05d}",
                    "description": rng.choice(
                        (
                            "maintenance parts",
                            "fuel",
                            "power",
                            "haulage",
                            "raw material",
                            "packaging",
                            "salaries",
                            "cement sales",
                        )
                    ),
                    "debit_amount": round(rng.uniform(0, 42_000), 2),
                    "credit_amount": round(rng.uniform(0, 42_000), 2),
                    "currency": "GBP",
                },
                {
                    "description": "text",
                    "debit_amount": "amount",
                    "credit_amount": "amount",
                    "cost_centre_code": "text",
                    "reference": "text",
                },
            )
        invoice_writer = self._writer(
            "source_finance",
            "fi_client_invoice",
            [
                "invoice_id",
                "client_account_ref",
                "site_ref",
                "issued_on",
                "due_on",
                "net_amount",
                "vat_amount",
                "currency",
                "status",
                "run_date",
            ],
        )
        invoice_rows = self.n(9_600)
        site_pool = [item["id"] for item in self.sites]
        for index in range(1, invoice_rows + 1):
            site = rng.choice(self.sites)
            issued = random_date(rng)
            net = round(rng.uniform(400, 86_000), 2)
            record_id = f"IN-{index:06d}"
            self._emit(
                invoice_writer,
                record_id,
                invoice_rows,
                {
                    "invoice_id": record_id,
                    "client_account_ref": site["account"],
                    "site_ref": site["id"],
                    "issued_on": fmt.format_date(issued),
                    "due_on": fmt.format_date(issued + timedelta(days=rng.choice((14, 30, 45)))),
                    "net_amount": net,
                    "vat_amount": round(net * 0.2, 2),
                    "currency": "GBP",
                    "status": rng.choice(("paid", "paid", "open", "overdue")),
                    "run_date": issued.isoformat(),
                },
                {
                    "net_amount": "amount",
                    "vat_amount": "amount",
                    "status": "text",
                    "site_ref": "fk",
                },
                {"site_ref": site_pool},
            )

    # -- documents -----------------------------------------------------------------------------

    def _build_documents(self) -> None:
        rng = self.streams.get("documents:plan")
        plan = (
            ("shift_handover", self.n(480), 0.0),
            ("technician_note", self.n(380), 0.0),
            ("supplier_contract", self.n(120), 0.7),
            ("qc_deviation", self.n(190), 0.4),
            ("delivery_pod", self.n(180), 1.0),
            ("calibration_certificate", self.n(50), 1.0),
        )
        index = 0
        for kind, count, scan_share in plan:
            for _ in range(count):
                index += 1
                document_id = f"cem-doc-{index:05d}"
                scanned = rng.random() < scan_share
                title, body, subject, evidence = self._document_body(kind, rng)
                document = self.docs.add(
                    document_id,
                    kind,
                    title,
                    body,
                    subject,
                    scanned=scanned,
                    evidence_for=evidence,
                )
                if kind == "shift_handover":
                    self._write_handover_row(document, subject, rng)
                for target in evidence:
                    self.sealed.add(
                        LatentRelationship(
                            subject,
                            target,
                            f"mentioned_together_in_{kind}",
                            [f"document:{document.object_key}"],
                            text_only=True,
                        )
                    )
        self.docs.write_index()

    def _write_handover_row(self, document, line_resource_id: str, rng) -> None:
        """One kl_shift_handover row per generated handover note, pointing at the document.

        The note text in SQL is the *excerpt*; the full content lives only in the object store,
        so a method that never opens the documents sees a truncated version of the evidence.
        """

        machine = next((item for item in self.machines if item["id"] == line_resource_id), None)
        author = rng.choice(self.employees)
        day = random_date(rng)
        self._handover_writer.write(
            [
                document.document_id,
                day.isoformat(),
                rng.choice(("A", "B", "C")),
                self._asset_label_variant(rng, machine["name"]) if machine else "",
                f"{author['given'][0]}.{author['surname'][0]}",
                document.excerpt,
                document.object_key,
            ]
        )

    def _document_body(self, kind: str, rng: random.Random) -> tuple[str, str, str, list[str]]:
        if kind == "shift_handover":
            kiln = rng.choice([m for m in self.machines if m["type"] == "kiln"] or self.machines)
            operator = rng.choice(self.employees)
            successor = rng.choice(self.employees)
            supplier = rng.choice(self.suppliers)
            day = random_date(rng)
            body = (
                f"Shift handover - {kiln['name']}, {rng.choice(('night', 'morning', 'afternoon'))} "
                f"shift {day.isoformat()}.\n\n"
                f"{rng.choice(('Kiln tripped', 'Feed interrupted', 'Cooler grate alarm'))} at "
                f"{rng.randrange(24):02d}:{rng.randrange(60):02d}. "
                f"{rng.choice(HANDOVER_CAUSES)} "
                f"Weighbridge {rng.randrange(1, 9)} was reading light on loaded trucks, so tickets "
                f"were re-keyed by hand.\n\n"
                f"Handed over to {successor['name']}. Spare parts ordered from "
                f"{supplier['name']} under PO-{day.year}-{rng.randrange(1, 4200):05d}."
            )
            return (
                f"Shift Handover Note {day.isoformat()}",
                body,
                kiln["id"],
                [operator["id"], successor["id"], supplier["id"]],
            )
        if kind == "technician_note":
            machine = rng.choice(self.machines)
            technician = rng.choice(self.employees)
            body = (
                f"Work order note for {self._asset_label_variant(rng, machine['name'])}.\n\n"
                f"Attended {rng.choice(TECHNICIAN_SYMPTOMS)}. "
                f"{rng.choice(TECHNICIAN_ACTIONS)}\n\n"
                f"Attended by {technician['name']} ({technician['number']}). "
                f"Follow-up required within {rng.randrange(2, 30)} days."
            )
            return (f"Technician Note {machine['name']}", body, machine["id"], [technician["id"]])
        if kind == "supplier_contract":
            supplier = rng.choice(self.suppliers)
            body = (
                f"Supply agreement between the plant and {supplier['name']} "
                f"(trading as {supplier['name'].split()[0]} Group).\n\n"
                f"Material: {supplier['material']}. Term: {rng.choice((12, 24, 36))} months from "
                f"{random_date(rng).isoformat()}. Payment terms {rng.choice((30, 45, 60))} "
                f"days.\n\n"
                f"Volume commitment {rng.randrange(2_000, 60_000)} tonnes per annum with a "
                f"tolerance of {rng.randrange(5, 20)} per cent. Price reviewed quarterly against "
                f"the published index."
            )
            return (f"Supply Agreement {supplier['code']}", body, supplier["id"], [])
        if kind == "qc_deviation":
            batch = rng.choice(self.batches)
            analyst = rng.choice(self.employees)
            body = (
                f"Deviation report for batch {batch['ref']} ({batch['grade']}).\n\n"
                f"{rng.choice(QC_FINDINGS)} "
                f"Batch placed on {rng.choice(('hold', 'quarantine'))} pending re-test.\n\n"
                f"Probable cause: {rng.choice(QC_CAUSES)}. "
                f"Raised by {analyst['name']}."
            )
            return (f"QC Deviation {batch['ref']}", body, batch["id"], [analyst["id"]])
        if kind == "delivery_pod":
            delivery = rng.choice(self.deliveries) if self.deliveries else None
            site = rng.choice(self.sites)
            driver = rng.choice(self.employees)
            body = (
                f"Proof of delivery.\n\nSite: {site['id']}. "
                f"Product: {rng.choice(PRODUCT_GRADES)}. "
                f"Quantity: {round(rng.uniform(6, 32), 1)} tonnes.\n\n"
                f"Driver: {driver['name']}. Received by site agent, signature illegible. "
                f"Time on site {rng.randrange(24):02d}:{rng.randrange(60):02d}."
            )
            subject = delivery["id"] if delivery else site["id"]
            return ("Proof of Delivery", body, subject, [site["id"], driver["id"]])
        scale = rng.choice(self.scales)
        technician = rng.choice(self.employees)
        body = (
            f"Calibration certificate for weighbridge {scale['ref']}.\n\n"
            f"Deviation measured at {round(scale['drift'], 3)} per cent across the range. "
            f"Accuracy class III. Next calibration due in 12 months.\n\n"
            f"Calibrated by {technician['name']}."
        )
        return (f"Calibration Certificate {scale['ref']}", body, scale["id"], [technician["id"]])

    # -- finalise ------------------------------------------------------------------------------

    def _emit(
        self,
        writer: TableWriter,
        record_id: str,
        expected_rows: int,
        row: dict,
        corruptible: dict[str, str],
        fk_pools: dict[str, list[str]] | None = None,
    ) -> None:
        """Apply the field-level defect pass, then write the row in column order."""

        corrupted = self.noise.apply_row(
            writer.table, record_id, expected_rows, row, corruptible, fk_pools
        )
        writer.write([corrupted.get(column) for column in writer.columns])

    def _entity(self, resource_id: str) -> EntityRecord:
        for entity in self.layer.entities:
            if entity.resource_id == resource_id:
                return entity
        raise KeyError(resource_id)

    def _finalise(self) -> None:
        self._apply_recall_floor()
        for writer in self._writers:
            qualified, rows, checksum = writer.close()
            self.manifest.add_table(qualified, rows, checksum)
        counts = self.layer.write(self.root)
        for key, value in counts.items():
            self.manifest.add_count(key, value)
        self.manifest.add_count("documents", len(self.docs.documents))
        self.manifest.add_count("defects", self.ledger.write(self.root / "defects.jsonl"))
        by_relation = self.sealed.write(self.root)
        self.manifest.add_count("latent_relationships", len(self.sealed.relationships))
        self.manifest.add_count("relation_types", len(by_relation))
        self.manifest.add_count("entity_layer_checksum_short", int(self.layer.checksum()[:8], 16))
        self.manifest.write(self.root / "manifest.json")

    def _apply_recall_floor(self) -> None:
        """Mark at most 1% of latent relationships as having every trace destroyed."""

        rng = self.streams.get("recall_floor")
        total = len(self.sealed.relationships)
        budget = int(total * 0.01)
        for relationship in rng.sample(self.sealed.relationships, min(budget, total)):
            relationship.destroyed = True


def generate(root: Path, tier: str = "medium", scale: float = 1.0) -> Manifest:
    root.mkdir(parents=True, exist_ok=True)
    return CementGenerator(root, tier, scale).build()
