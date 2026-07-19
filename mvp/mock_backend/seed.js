/* Manju mock backend — seed fixtures for "Mock Cement Factory".
   Shapes follow openapi.yaml. Everything here is demo data; the real backend
   replaces this entire process (see BACKEND_INTEGRATION.md). */

const P = (key, label, value, source_id, dataset, record) => ({
  key,
  label,
  value,
  source: { source_id, dataset, record },
});
const C = (
  source,
  connection_type,
  target,
  provenance = "human",
  confidence = 1,
) => ({ source, connection_type, target, provenance, confidence });

/* ------------------------------ projects ------------------------------ */
const projects = [
  {
    resource_id: "proj-ops",
    resource_type: "project",
    name: "Plant Operations · BAU",
    icon: "⚙️",
    color: "#0891b2",
    description:
      "Day-to-day production from quarry to dispatch — crushing, pyro-processing, grinding, packing and warehouse operations of the plant.",
  },
  {
    resource_id: "proj-iot",
    resource_type: "project",
    name: "IoT Monitoring & Alerts",
    icon: "📡",
    color: "#7c3aed",
    description:
      "Live telemetry across the plant: shell temperatures, vibration, emissions, silo levels and fleet GPS — with alerting on anomalies.",
  },
  {
    resource_id: "proj-energy",
    resource_type: "project",
    name: "Energy Efficiency",
    icon: "⚡",
    color: "#d97706",
    description:
      "Cut thermal and electrical energy per tonne of clinker; tie fuel spend to kiln behaviour and grinding performance.",
  },
];

/* ------------------------------- topics ------------------------------- */
const topics = [
  {
    resource_id: "top-machinery",
    resource_type: "topic",
    name: "Machinery",
    color: "#d97706",
    description:
      "Fixed and mobile production equipment — crushers, mills, kilns, coolers, packers, silos and quarry machines.",
    template: { kind: "sql", identity_key: "asset_id" },
    sources: [
      {
        source_id: "ds-asset-registry",
        name: "Asset Registry",
        kind: "sql",
        system: "snowflake",
        freshness: "quarterly",
        record_count: 1450,
        description:
          "Master registry of every plant asset with type, area and criticality rating.",
        schema: [
          ["asset_id", "str"],
          ["name", "str"],
          ["type", "str"],
          ["area", "str"],
          ["status", "str"],
          ["criticality", "str"],
          ["install_date", "date"],
        ],
      },
      {
        source_id: "ds-maint",
        name: "Maintenance Records",
        kind: "sql",
        system: "snowflake",
        freshness: "weekly",
        record_count: 18700,
        description:
          "Work orders, downtime and cost against the asset registry.",
        schema: [
          ["wo_id", "str"],
          ["asset_id", "str"],
          ["date", "date"],
          ["type", "str"],
          ["downtime_hr", "num"],
          ["cost", "num"],
        ],
      },
      {
        source_id: "ds-kiln-logs",
        name: "Kiln Operation Logs",
        kind: "document",
        system: "mongodb",
        freshness: "daily",
        record_count: 36000,
        description:
          "Hand-written kiln pulpit shift logs, OCR’d nightly into documents.",
        schema: [
          ["log_date", "date"],
          ["kiln_id", "str"],
          ["batch_id", "str"],
          ["burn_temp_c", "num"],
          ["fuel_rate_tph", "num"],
          ["downtime_min", "num"],
        ],
      },
    ],
  },
  {
    resource_id: "top-buildings",
    resource_type: "topic",
    name: "Buildings",
    color: "#64748b",
    description:
      "Facilities on the plant campus — production halls, warehouse, office, canteen, lab and gatehouse.",
    template: { kind: "sql", identity_key: "facility_id" },
    sources: [
      {
        source_id: "ds-facility",
        name: "Facility Registry",
        kind: "sql",
        system: "snowflake",
        freshness: "quarterly",
        record_count: 64,
        description:
          "Campus facility master with function, floor area and occupancy.",
        schema: [
          ["facility_id", "str"],
          ["name", "str"],
          ["function", "str"],
          ["area_m2", "num"],
          ["occupancy", "num"],
          ["year_built", "num"],
        ],
      },
    ],
  },
  {
    resource_id: "top-vehicles",
    resource_type: "topic",
    name: "Vehicles",
    color: "#2563eb",
    description:
      "The haulage and yard fleet — bulk tankers, flatbeds, loaders and forklifts.",
    template: { kind: "sql", identity_key: "vehicle_id" },
    sources: [
      {
        source_id: "ds-fleet",
        name: "Fleet Registry",
        kind: "sql",
        system: "snowflake",
        freshness: "monthly",
        record_count: 42,
        description: "Vehicle master with class, capacity and registration.",
        schema: [
          ["vehicle_id", "str"],
          ["class", "str"],
          ["capacity_t", "num"],
          ["status", "str"],
          ["registered", "date"],
        ],
      },
      {
        source_id: "ds-gps",
        name: "GPS Telemetry",
        kind: "sql",
        system: "snowflake",
        freshness: "live",
        record_count: 4500000,
        description: "Live GPS position, speed and load state from the fleet.",
        schema: [
          ["ts", "ts"],
          ["vehicle_id", "str"],
          ["lat", "num"],
          ["lng", "num"],
          ["speed_kmh", "num"],
          ["load_state", "str"],
        ],
      },
    ],
  },
  {
    resource_id: "top-sensors",
    resource_type: "topic",
    name: "Sensors",
    color: "#0d9488",
    description:
      "IoT sensor estate — shell thermometers, vibration probes, emission monitors, silo level radars, GPS units and energy meters.",
    template: { kind: "sql", identity_key: "sensor_id" },
    sources: [
      {
        source_id: "ds-sensor-registry",
        name: "Sensor Registry",
        kind: "sql",
        system: "snowflake",
        freshness: "monthly",
        record_count: 380,
        description:
          "Installed sensor master: kind, unit, mount point, calibration.",
        schema: [
          ["sensor_id", "str"],
          ["kind", "str"],
          ["unit", "str"],
          ["mounted_on", "str"],
          ["installed", "date"],
          ["status", "str"],
        ],
      },
      {
        source_id: "ds-telemetry",
        name: "Telemetry Stream",
        kind: "sql",
        system: "snowflake",
        freshness: "live",
        record_count: 8200000,
        description:
          "High-frequency sensor readings landed from the plant message bus.",
        schema: [
          ["ts", "ts"],
          ["sensor_id", "str"],
          ["value", "num"],
          ["unit", "str"],
          ["quality", "str"],
        ],
      },
    ],
  },
  {
    resource_id: "top-employees",
    resource_type: "topic",
    name: "Employees",
    color: "#dc2626",
    description:
      "Plant workforce. One employee entity joins the salary table, the id→name mapping and the shift roster.",
    template: { kind: "sql", identity_key: "employee_id" },
    sources: [
      {
        source_id: "ds-emp-idmap",
        name: "ID → Name Mapping",
        kind: "sql",
        system: "snowflake",
        freshness: "monthly",
        record_count: 412,
        description:
          "HR master mapping employee ids to legal names, roles and departments.",
        schema: [
          ["employee_id", "str"],
          ["full_name", "str"],
          ["role", "str"],
          ["department", "str"],
          ["hire_date", "date"],
        ],
      },
      {
        source_id: "ds-emp-salary",
        name: "Salary Table",
        kind: "sql",
        system: "snowflake",
        freshness: "monthly",
        record_count: 412,
        description: "Monthly gross salary and grade per employee id.",
        schema: [
          ["employee_id", "str"],
          ["monthly_salary", "num"],
          ["currency", "str"],
          ["grade", "str"],
        ],
      },
      {
        source_id: "ds-emp-roster",
        name: "Shift Roster",
        kind: "document",
        system: "mongodb",
        freshness: "weekly",
        record_count: 6400,
        description:
          "Weekly shift rosters and worked hours by area — filed as HR spreadsheets.",
        schema: [
          ["roster_id", "str"],
          ["employee_id", "str"],
          ["area", "str"],
          ["shift", "str"],
          ["hours", "num"],
        ],
      },
    ],
  },
  {
    resource_id: "top-suppliers",
    resource_type: "topic",
    name: "Suppliers",
    color: "#7c3aed",
    description:
      "Raw material, fuel, packaging and spare-part suppliers with commercial terms.",
    template: { kind: "sql", identity_key: "supplier_id" },
    sources: [
      {
        source_id: "ds-supplier",
        name: "Supplier Master",
        kind: "sql",
        system: "snowflake",
        freshness: "monthly",
        record_count: 320,
        description:
          "Supplier master with category, country, rating and lead time.",
        schema: [
          ["supplier_id", "str"],
          ["name", "str"],
          ["category", "str"],
          ["country", "str"],
          ["rating", "num"],
          ["lead_time_d", "num"],
        ],
      },
      {
        source_id: "ds-po",
        name: "Purchase Orders",
        kind: "sql",
        system: "snowflake",
        freshness: "daily",
        record_count: 14200,
        description:
          "Purchase orders against suppliers for materials, fuel and spares.",
        schema: [
          ["po_id", "str"],
          ["supplier_id", "str"],
          ["material", "str"],
          ["qty_tonnes", "num"],
          ["price", "num"],
          ["status", "str"],
        ],
      },
    ],
  },
  {
    resource_id: "top-batches",
    resource_type: "topic",
    name: "Production Batches",
    color: "#16a34a",
    description:
      "Clinker batches through pyro-processing, their mill runs and QC results.",
    template: { kind: "sql", identity_key: "batch_id" },
    sources: [
      {
        source_id: "ds-clinker",
        name: "Clinker Batches",
        kind: "sql",
        system: "snowflake",
        freshness: "daily",
        record_count: 22000,
        description:
          "Per-batch clinker output with mineralogy and quality flags.",
        schema: [
          ["batch_id", "str"],
          ["kiln_id", "str"],
          ["date", "date"],
          ["clinker_tonnes", "num"],
          ["free_lime_pct", "num"],
          ["quality_flag", "str"],
        ],
      },
      {
        source_id: "ds-mill-runs",
        name: "Mill Runs",
        kind: "sql",
        system: "snowflake",
        freshness: "daily",
        record_count: 28000,
        description: "Finish-mill runs grinding clinker into cement types.",
        schema: [
          ["run_id", "str"],
          ["mill_id", "str"],
          ["cement_type", "str"],
          ["output_tonnes", "num"],
          ["blaine", "num"],
          ["clinker_batch", "str"],
        ],
      },
      {
        source_id: "ds-qc",
        name: "QC Tests",
        kind: "sql",
        system: "snowflake",
        freshness: "daily",
        record_count: 9800,
        description:
          "28-day strength, setting time and chemistry on batch samples.",
        schema: [
          ["test_id", "str"],
          ["batch_id", "str"],
          ["strength_28d_mpa", "num"],
          ["setting_min", "num"],
          ["pass", "bool"],
        ],
      },
    ],
  },
];

/* ------------------------------ entities ------------------------------ */
const entities = [];
const connections = [];

/* -- machinery -- */
const machines = [
  [
    "ent-crush-01",
    "CRUSH-01",
    "Primary Crusher",
    "crusher",
    "Quarry",
    "A",
    "2011-04-02",
    "Jaw crusher reducing quarried limestone to raw-mill feed size.",
  ],
  [
    "ent-rmill-01",
    "RMILL-01",
    "Raw Mill",
    "vertical_mill",
    "Raw Grinding",
    "A",
    "2012-08-15",
    "Vertical roller mill grinding crushed limestone and clay into raw meal.",
  ],
  [
    "ent-preh-01",
    "PREH-01",
    "Preheater Tower",
    "preheater",
    "Pyro",
    "A",
    "2009-02-20",
    "Five-stage cyclone preheater tower feeding calcined meal to both kilns.",
  ],
  [
    "ent-kiln-1",
    "KILN-1",
    "Kiln Line 1",
    "rotary_kiln",
    "Pyro",
    "A",
    "2009-03-01",
    "Rotary kiln line 1 — 3,300 tpd clinker capacity.",
  ],
  [
    "ent-kiln-2",
    "KILN-2",
    "Kiln Line 2",
    "rotary_kiln",
    "Pyro",
    "A",
    "2013-06-11",
    "Rotary kiln line 2 — 3,600 tpd clinker capacity; the pyro heart of the plant.",
  ],
  [
    "ent-cool-01",
    "COOL-01",
    "Clinker Cooler",
    "grate_cooler",
    "Pyro",
    "A",
    "2013-06-11",
    "Grate cooler recovering heat from hot clinker into secondary air.",
  ],
  [
    "ent-cmill-1",
    "CMILL-1",
    "Cement Mill 1",
    "ball_mill",
    "Grinding",
    "A",
    "2014-08-12",
    "Finish ball mill 1 grinding clinker and gypsum into CEM-I types.",
  ],
  [
    "ent-cmill-2",
    "CMILL-2",
    "Cement Mill 2",
    "ball_mill",
    "Grinding",
    "B",
    "2016-03-30",
    "Finish ball mill 2 for blended CEM-II types.",
  ],
  [
    "ent-silo-a",
    "SILO-A",
    "Cement Silo A",
    "storage_silo",
    "Storage",
    "B",
    "2010-05-18",
    "Finished-cement silo A — 4,800 t, CEM-II service.",
  ],
  [
    "ent-silo-b",
    "SILO-B",
    "Cement Silo B",
    "storage_silo",
    "Storage",
    "B",
    "2010-05-18",
    "Finished-cement silo B — 4,800 t, mixed service.",
  ],
  [
    "ent-silo-c",
    "SILO-C",
    "Cement Silo C",
    "storage_silo",
    "Storage",
    "C",
    "2015-09-02",
    "Finished-cement silo C — 3,200 t, CEM-I service.",
  ],
  [
    "ent-pack-1",
    "PACK-1",
    "Packer Line 1",
    "packer",
    "Packing",
    "B",
    "2014-01-22",
    "Rotary packer line 1 — 50 kg bags, 2,400 bags/h.",
  ],
  [
    "ent-pack-2",
    "PACK-2",
    "Packer Line 2",
    "packer",
    "Packing",
    "B",
    "2018-10-05",
    "Rotary packer line 2 with automatic palletizer.",
  ],
  [
    "ent-exc-01",
    "EXC-01",
    "Excavator EXC-01",
    "excavator",
    "Quarry",
    "C",
    "2019-05-20",
    "Hydraulic excavator loading blasted limestone at the quarry face.",
  ],
  [
    "ent-exc-02",
    "EXC-02",
    "Excavator EXC-02",
    "excavator",
    "Quarry",
    "C",
    "2021-11-08",
    "Hydraulic excavator on overburden and haul-road duty.",
  ],
];
const maintDemo = {
  "ent-kiln-2": ["2026-06-20", 14.0, 44200],
  "ent-cmill-1": ["2026-06-18", 6.0, 5400],
  "ent-crush-01": ["2026-07-01", 9.5, 12800],
  "ent-preh-01": ["2026-05-30", 3.0, 2100],
  "ent-pack-1": ["2026-07-10", 2.5, 900],
};
machines.forEach(([rid, aid, name, type, area, crit, inst, desc], i) => {
  const props = [
    P("asset_id", "Asset ID", aid, "ds-asset-registry", "Asset Registry", aid),
    P("type", "Type", type, "ds-asset-registry", "Asset Registry", aid),
    P("area", "Area", area, "ds-asset-registry", "Asset Registry", aid),
    P(
      "status",
      "Status",
      "running",
      "ds-asset-registry",
      "Asset Registry",
      aid,
    ),
    P(
      "criticality",
      "Criticality",
      crit,
      "ds-asset-registry",
      "Asset Registry",
      aid,
    ),
    P(
      "install_date",
      "Installed",
      inst,
      "ds-asset-registry",
      "Asset Registry",
      aid,
    ),
  ];
  const m = maintDemo[rid] || [
    "2026-06-0" + ((i % 9) + 1),
    (i % 4) * 1.5,
    800 + i * 310,
  ];
  props.push(
    P(
      "last_maintenance",
      "Last maintenance",
      m[0],
      "ds-maint",
      "Maintenance Records",
      "WO-88" + (200 + i),
    ),
  );
  props.push(
    P(
      "downtime_hr_30d",
      "Downtime (30d, h)",
      m[1],
      "ds-maint",
      "Maintenance Records",
      "WO-88" + (200 + i),
    ),
  );
  props.push(
    P(
      "maint_cost_ytd",
      "Maintenance cost YTD",
      m[2],
      "ds-maint",
      "Maintenance Records",
      "WO-88" + (200 + i),
    ),
  );
  if (rid === "ent-kiln-1" || rid === "ent-kiln-2") {
    props.push(
      P(
        "burn_temp_c",
        "Burn temp (°C)",
        rid === "ent-kiln-2" ? 1448 : 1455,
        "ds-kiln-logs",
        "Kiln Operation Logs",
        "LOG-2607-" + (17 + i),
      ),
    );
    props.push(
      P(
        "fuel_rate_tph",
        "Fuel rate (t/h)",
        rid === "ent-kiln-2" ? 8.2 : 7.9,
        "ds-kiln-logs",
        "Kiln Operation Logs",
        "LOG-2607-" + (17 + i),
      ),
    );
  }
  entities.push({
    resource_id: rid,
    resource_type: "entity",
    topic_id: "top-machinery",
    name,
    description: desc,
    properties: props,
    source_bindings: [
      { source_id: "ds-asset-registry", external_key: aid },
      { source_id: "ds-maint", external_key: aid },
    ],
  });
});

/* -- buildings -- */
const buildings = [
  [
    "ent-office",
    "FAC-OFFICE",
    "Head Office",
    "administration",
    2400,
    86,
    2012,
    "Three-storey administration building: plant management, finance, HR and the control-room annex.",
  ],
  [
    "ent-canteen",
    "FAC-CANTEEN",
    "Employee Canteen",
    "welfare",
    620,
    140,
    2014,
    "Staff canteen and rest rooms serving all three shifts.",
  ],
  [
    "ent-lab",
    "FAC-LAB",
    "QC Laboratory",
    "quality",
    480,
    12,
    2013,
    "Quality-control laboratory running chemistry and 28-day strength tests.",
  ],
  [
    "ent-workshop",
    "FAC-WORKSHOP",
    "Maintenance Workshop",
    "maintenance",
    1350,
    24,
    2011,
    "Mechanical and electrical workshop with spare-parts store.",
  ],
  [
    "ent-warehouse",
    "FAC-WAREHOUSE",
    "Dispatch Warehouse",
    "logistics",
    5200,
    18,
    2015,
    "Palletized bag storage and truck loading bays for dispatch.",
  ],
  [
    "ent-millhall",
    "FAC-MILLHALL",
    "Mill Hall",
    "production",
    3100,
    9,
    2014,
    "Enclosed hall housing both finish cement mills.",
  ],
  [
    "ent-packhouse",
    "FAC-PACKHOUSE",
    "Packing House",
    "production",
    1900,
    22,
    2014,
    "Bagging and palletizing building fed from the cement silos.",
  ],
  [
    "ent-gate",
    "FAC-GATE",
    "Gate House",
    "security",
    90,
    4,
    2010,
    "Main gate security and weighbridge control.",
  ],
];
buildings.forEach(([rid, fid, name, fn, area, occ, year, desc]) => {
  entities.push({
    resource_id: rid,
    resource_type: "entity",
    topic_id: "top-buildings",
    name,
    description: desc,
    properties: [
      P(
        "facility_id",
        "Facility ID",
        fid,
        "ds-facility",
        "Facility Registry",
        fid,
      ),
      P("function", "Function", fn, "ds-facility", "Facility Registry", fid),
      P(
        "area_m2",
        "Floor area (m²)",
        area,
        "ds-facility",
        "Facility Registry",
        fid,
      ),
      P("occupancy", "Occupancy", occ, "ds-facility", "Facility Registry", fid),
      P("year_built", "Built", year, "ds-facility", "Facility Registry", fid),
    ],
    source_bindings: [{ source_id: "ds-facility", external_key: fid }],
  });
});

/* -- vehicles -- */
const vehicles = [
  [
    "ent-trk-101",
    "TRK-101",
    "Bulk Tanker TRK-101",
    "bulk_tanker",
    32,
    "en_route",
    54,
    "loaded",
  ],
  [
    "ent-trk-102",
    "TRK-102",
    "Bulk Tanker TRK-102",
    "bulk_tanker",
    32,
    "loading",
    0,
    "loading",
  ],
  [
    "ent-trk-103",
    "TRK-103",
    "Flatbed TRK-103",
    "flatbed",
    28,
    "en_route",
    61,
    "loaded",
  ],
  [
    "ent-trk-104",
    "TRK-104",
    "Flatbed TRK-104",
    "flatbed",
    28,
    "idle",
    0,
    "empty",
  ],
  [
    "ent-trk-105",
    "TRK-105",
    "Bulk Tanker TRK-105",
    "bulk_tanker",
    36,
    "maintenance",
    0,
    "empty",
  ],
  [
    "ent-trk-106",
    "TRK-106",
    "Flatbed TRK-106",
    "flatbed",
    28,
    "en_route",
    48,
    "loaded",
  ],
  [
    "ent-flt-01",
    "FLT-01",
    "Forklift FLT-01",
    "forklift",
    3,
    "active",
    6,
    "pallet",
  ],
  [
    "ent-flt-02",
    "FLT-02",
    "Forklift FLT-02",
    "forklift",
    3,
    "active",
    4,
    "empty",
  ],
  [
    "ent-ldr-01",
    "LDR-01",
    "Wheel Loader LDR-01",
    "wheel_loader",
    8,
    "active",
    12,
    "loaded",
  ],
  ["ent-van-01", "VAN-01", "Crew Van VAN-01", "van", 1, "idle", 0, "empty"],
];
vehicles.forEach(([rid, vid, name, cls, cap, status, speed, load]) => {
  entities.push({
    resource_id: rid,
    resource_type: "entity",
    topic_id: "top-vehicles",
    name,
    description: `${cls.replace("_", " ")} — ${cap} t capacity, currently ${status.replace("_", " ")}.`,
    properties: [
      P("vehicle_id", "Vehicle ID", vid, "ds-fleet", "Fleet Registry", vid),
      P("class", "Class", cls, "ds-fleet", "Fleet Registry", vid),
      P("capacity_t", "Capacity (t)", cap, "ds-fleet", "Fleet Registry", vid),
      P("status", "Status", status, "ds-fleet", "Fleet Registry", vid),
      P(
        "speed_kmh",
        "Speed (km/h)",
        speed,
        "ds-gps",
        "GPS Telemetry",
        vid + "@latest",
      ),
      P(
        "load_state",
        "Load state",
        load,
        "ds-gps",
        "GPS Telemetry",
        vid + "@latest",
      ),
    ],
    source_bindings: [
      { source_id: "ds-fleet", external_key: vid },
      { source_id: "ds-gps", external_key: vid },
    ],
  });
});

/* -- sensors -- */
const sensors = [
  [
    "ent-sm-01",
    "SM-01",
    "temperature",
    "°C",
    "ent-kiln-1",
    312,
    "Shell-temperature scanner on kiln line 1.",
  ],
  [
    "ent-sm-02",
    "SM-02",
    "temperature",
    "°C",
    "ent-kiln-2",
    341,
    "Shell-temperature scanner on kiln line 2.",
  ],
  [
    "ent-sm-03",
    "SM-03",
    "vibration",
    "mm/s",
    "ent-cmill-1",
    4.2,
    "Bearing vibration probe on cement mill 1.",
  ],
  [
    "ent-sm-04",
    "SM-04",
    "vibration",
    "mm/s",
    "ent-cmill-2",
    2.8,
    "Bearing vibration probe on cement mill 2.",
  ],
  [
    "ent-sm-05",
    "SM-05",
    "emission",
    "mg/Nm³",
    "ent-kiln-1",
    388,
    "Stack NOx/dust continuous emission monitor, line 1.",
  ],
  [
    "ent-sm-06",
    "SM-06",
    "emission",
    "mg/Nm³",
    "ent-kiln-2",
    455,
    "Stack NOx/dust continuous emission monitor, line 2.",
  ],
  [
    "ent-sm-07",
    "SM-07",
    "level",
    "%",
    "ent-silo-a",
    78.4,
    "Radar level transmitter, cement silo A.",
  ],
  [
    "ent-sm-08",
    "SM-08",
    "level",
    "%",
    "ent-silo-b",
    41.2,
    "Radar level transmitter, cement silo B.",
  ],
  [
    "ent-sm-09",
    "SM-09",
    "level",
    "%",
    "ent-silo-c",
    12.0,
    "Radar level transmitter, cement silo C — low-stock alert armed.",
  ],
  [
    "ent-sm-10",
    "SM-10",
    "gps",
    "deg",
    "ent-trk-101",
    54,
    "Telematics GPS unit on bulk tanker TRK-101.",
  ],
  [
    "ent-sm-11",
    "SM-11",
    "energy",
    "kWh",
    "ent-millhall",
    98400,
    "Sub-meter measuring mill-hall electrical consumption.",
  ],
  [
    "ent-sm-12",
    "SM-12",
    "temperature",
    "°C",
    null,
    864,
    "Cyclone gas-temperature probe, preheater stage 4 — mount point pending confirmation.",
  ],
];
sensors.forEach(([rid, sid, kind, unit, target, val, desc]) => {
  entities.push({
    resource_id: rid,
    resource_type: "entity",
    topic_id: "top-sensors",
    name: `Sensor ${sid}`,
    description: desc,
    properties: [
      P(
        "sensor_id",
        "Sensor ID",
        sid,
        "ds-sensor-registry",
        "Sensor Registry",
        sid,
      ),
      P("kind", "Kind", kind, "ds-sensor-registry", "Sensor Registry", sid),
      P("unit", "Unit", unit, "ds-sensor-registry", "Sensor Registry", sid),
      P(
        "status",
        "Status",
        "online",
        "ds-sensor-registry",
        "Sensor Registry",
        sid,
      ),
      P(
        "last_value",
        "Last value",
        val,
        "ds-telemetry",
        "Telemetry Stream",
        sid + "@latest",
      ),
    ],
    source_bindings: [
      { source_id: "ds-sensor-registry", external_key: sid },
      { source_id: "ds-telemetry", external_key: sid },
    ],
    _monitors: target,
  });
});

/* -- employees (join story: idmap + salary + roster) -- */
const first = [
  "Rachel",
  "Kwame",
  "Mei",
  "Tunde",
  "Sofia",
  "Yusuf",
  "Elena",
  "Kofi",
  "Amara",
  "Daniel",
  "Fatima",
  "Jonas",
  "Priya",
  "Samuel",
  "Ngozi",
  "Viktor",
  "Lucia",
  "Ahmed",
  "Grace",
  "Mateo",
  "Zainab",
  "Henrik",
  "Aisha",
  "Pavel",
  "Naomi",
  "Ibrahim",
  "Clara",
  "Femi",
  "Ingrid",
  "Omar",
  "Tara",
  "Bright",
  "Hana",
  "Luca",
  "Adaeze",
  "Marco",
  "Selin",
  "Kojo",
  "Vera",
  "Emeka",
];
const last = [
  "Okonkwo",
  "Mensah",
  "Chen",
  "Adeyemi",
  "Rossi",
  "Diallo",
  "Petrova",
  "Boateng",
  "Ndiaye",
  "Weber",
  "Hassan",
  "Berg",
  "Sharma",
  "Osei",
  "Eze",
  "Novak",
  "Moretti",
  "Farouk",
  "Ampofo",
  "Silva",
  "Bello",
  "Larsen",
  "Kamara",
  "Horak",
  "Tanaka",
  "Sall",
  "Fischer",
  "Ade",
  "Nilsen",
  "Rashid",
  "Quinn",
  "Owusu",
  "Sato",
  "Bianchi",
  "Obi",
  "Ricci",
  "Demir",
  "Asante",
  "Kovac",
  "Nwosu",
];
const roleDef = [
  ["kiln_operator", "Pyro", 4, 5200],
  ["mill_operator", "Grinding", 4, 4800],
  ["packer", "Packing", 6, 3200],
  ["driver", "Logistics", 6, 3600],
  ["lab_technician", "Quality", 3, 4200],
  ["maintenance_tech", "Maintenance", 6, 4600],
  ["electrician", "Maintenance", 3, 4900],
  ["hr_staff", "Admin", 2, 4100],
  ["sales", "Admin", 3, 5400],
  ["plant_manager", "Admin", 3, 8800],
];
let ei = 0;
roleDef.forEach(([role, dept, count, baseSalary]) => {
  for (let k = 0; k < count; k++) {
    const id = "E-" + (3301 + ei);
    const nm = `${first[ei]} ${last[ei]}`;
    const shift = ["A", "B", "C"][ei % 3];
    const salary = baseSalary + (ei % 5) * 140;
    const hireYear = 2012 + (ei % 13);
    entities.push({
      resource_id: "ent-emp-" + (3301 + ei),
      resource_type: "entity",
      topic_id: "top-employees",
      name: nm,
      description: `${role.replace(/_/g, " ")} in ${dept}, shift ${shift}.`,
      properties: [
        P(
          "employee_id",
          "Employee ID",
          id,
          "ds-emp-idmap",
          "ID → Name Mapping",
          id,
        ),
        P(
          "full_name",
          "Full name",
          nm,
          "ds-emp-idmap",
          "ID → Name Mapping",
          id,
        ),
        P("role", "Role", role, "ds-emp-idmap", "ID → Name Mapping", id),
        P(
          "department",
          "Department",
          dept,
          "ds-emp-idmap",
          "ID → Name Mapping",
          id,
        ),
        P(
          "hire_date",
          "Hired",
          `${hireYear}-0${(ei % 9) + 1}-15`,
          "ds-emp-idmap",
          "ID → Name Mapping",
          id,
        ),
        P(
          "monthly_salary",
          "Monthly salary",
          salary,
          "ds-emp-salary",
          "Salary Table",
          id,
        ),
        P(
          "grade",
          "Grade",
          "G" + (2 + (ei % 4)),
          "ds-emp-salary",
          "Salary Table",
          id,
        ),
        P(
          "shift",
          "Shift",
          shift,
          "ds-emp-roster",
          "Shift Roster",
          "RS-" + (2200 + ei),
        ),
        P(
          "hours_30d",
          "Hours (30d)",
          152 + (ei % 4) * 8,
          "ds-emp-roster",
          "Shift Roster",
          "RS-" + (2200 + ei),
        ),
      ],
      source_bindings: [
        { source_id: "ds-emp-idmap", external_key: id },
        { source_id: "ds-emp-salary", external_key: id },
        { source_id: "ds-emp-roster", external_key: id },
      ],
    });
    ei++;
  }
});

/* -- suppliers -- */
const suppliers = [
  [
    "ent-sup-014",
    "SUP-014",
    "Calx Aggregates",
    "limestone",
    "GH",
    4.6,
    3,
    "Primary high-grade limestone supplier from the northern quarry belt.",
  ],
  [
    "ent-sup-031",
    "SUP-031",
    "Gypsum Co.",
    "gypsum",
    "TG",
    4.1,
    9,
    "Gypsum for cement setting-time control.",
  ],
  [
    "ent-sup-009",
    "SUP-009",
    "AshStream",
    "fly_ash",
    "NG",
    3.8,
    14,
    "Fly ash for CEM-II blended cements.",
  ],
  [
    "ent-sup-022",
    "SUP-022",
    "PetroFuel Ltd",
    "petcoke",
    "NG",
    4.0,
    21,
    "Petroleum coke fuel for both kiln lines.",
  ],
  [
    "ent-sup-040",
    "SUP-040",
    "BagPack Industries",
    "packaging",
    "GH",
    4.4,
    7,
    "50 kg bag stock and pallet wrap for the packing house.",
  ],
  [
    "ent-sup-055",
    "SUP-055",
    "SpareParts GmbH",
    "spares",
    "DE",
    4.7,
    28,
    "OEM spares for mills, kilns and packers.",
  ],
];
suppliers.forEach(([rid, sid, name, cat, ctry, rating, lead, desc]) => {
  entities.push({
    resource_id: rid,
    resource_type: "entity",
    topic_id: "top-suppliers",
    name,
    description: desc,
    properties: [
      P(
        "supplier_id",
        "Supplier ID",
        sid,
        "ds-supplier",
        "Supplier Master",
        sid,
      ),
      P("category", "Category", cat, "ds-supplier", "Supplier Master", sid),
      P("country", "Country", ctry, "ds-supplier", "Supplier Master", sid),
      P("rating", "Rating", rating, "ds-supplier", "Supplier Master", sid),
      P(
        "lead_time_d",
        "Lead time (days)",
        lead,
        "ds-supplier",
        "Supplier Master",
        sid,
      ),
      P(
        "open_pos",
        "Open POs",
        1 + (sid.charCodeAt(4) % 4),
        "ds-po",
        "Purchase Orders",
        "PO-70" + sid.slice(4),
      ),
      P(
        "ytd_spend",
        "YTD spend",
        42000 + (sid.charCodeAt(5) % 9) * 18500,
        "ds-po",
        "Purchase Orders",
        "PO-70" + sid.slice(4),
      ),
    ],
    source_bindings: [
      { source_id: "ds-supplier", external_key: sid },
      { source_id: "ds-po", external_key: sid },
    ],
  });
});

/* -- production batches -- */
for (let b = 0; b < 12; b++) {
  const bid = "CLK-2607-" + (101 + b);
  const kiln = b % 2 === 0 ? "KILN-1" : "KILN-2";
  const flag = b === 7 ? "LOW-C3S" : "OK";
  const strength = b === 7 ? 38.2 : 44 + (b % 5) * 1.3;
  entities.push({
    resource_id: "ent-batch-" + (101 + b),
    resource_type: "entity",
    topic_id: "top-batches",
    name: "Batch " + bid,
    description: `Clinker batch ${bid} from ${kiln} on 2026-07-${String(2 + b).padStart(2, "0")}${flag !== "OK" ? " — flagged " + flag : ""}.`,
    properties: [
      P("batch_id", "Batch ID", bid, "ds-clinker", "Clinker Batches", bid),
      P("kiln_id", "Kiln", kiln, "ds-clinker", "Clinker Batches", bid),
      P(
        "date",
        "Date",
        `2026-07-${String(2 + b).padStart(2, "0")}`,
        "ds-clinker",
        "Clinker Batches",
        bid,
      ),
      P(
        "clinker_tonnes",
        "Clinker (t)",
        2900 + (b % 6) * 110,
        "ds-clinker",
        "Clinker Batches",
        bid,
      ),
      P(
        "free_lime_pct",
        "Free lime (%)",
        flag === "OK" ? 1.1 + (b % 4) * 0.2 : 2.9,
        "ds-clinker",
        "Clinker Batches",
        bid,
      ),
      P(
        "quality_flag",
        "Quality flag",
        flag,
        "ds-clinker",
        "Clinker Batches",
        bid,
      ),
      P(
        "cement_type",
        "Cement type",
        b % 3 === 0 ? "CEM-I-52.5" : "CEM-II-42.5",
        "ds-mill-runs",
        "Mill Runs",
        "MR-99" + (10 + b),
      ),
      P(
        "strength_28d_mpa",
        "28d strength (MPa)",
        Number(strength.toFixed(1)),
        "ds-qc",
        "QC Tests",
        "QC-55" + (100 + b),
      ),
      P(
        "qc_pass",
        "QC pass",
        flag === "OK",
        "ds-qc",
        "QC Tests",
        "QC-55" + (100 + b),
      ),
    ],
    source_bindings: [{ source_id: "ds-clinker", external_key: bid }],
  });
  /* batch 108 (the LOW-C3S batch) has uncertain kiln origin — proposed via candidate cand-5 instead */
  if (b !== 7)
    connections.push(
      C(
        "ent-batch-" + (101 + b),
        "produced_by",
        kiln === "KILN-1" ? "ent-kiln-1" : "ent-kiln-2",
        "system",
      ),
    );
}

/* ----------------------------- connections ---------------------------- */
/* production chain (feeds) */
[
  ["ent-exc-01", "ent-crush-01"],
  ["ent-exc-02", "ent-crush-01"],
  ["ent-crush-01", "ent-rmill-01"],
  ["ent-rmill-01", "ent-preh-01"],
  ["ent-preh-01", "ent-kiln-1"],
  ["ent-preh-01", "ent-kiln-2"],
  ["ent-kiln-1", "ent-cool-01"],
  ["ent-kiln-2", "ent-cool-01"],
  ["ent-cool-01", "ent-cmill-1"],
  ["ent-cool-01", "ent-cmill-2"],
  ["ent-cmill-1", "ent-silo-a"],
  ["ent-cmill-1", "ent-silo-b"],
  ["ent-cmill-2", "ent-silo-b"],
  ["ent-cmill-2", "ent-silo-c"],
  ["ent-silo-a", "ent-pack-1"],
  ["ent-silo-b", "ent-pack-1"],
  ["ent-silo-b", "ent-pack-2"],
  ["ent-silo-c", "ent-pack-2"],
  ["ent-pack-1", "ent-warehouse"],
  ["ent-pack-2", "ent-warehouse"],
].forEach(([a, b]) => connections.push(C(a, "feeds", b, "system")));

/* located_in */
[
  ["ent-cmill-1", "ent-millhall"],
  ["ent-cmill-2", "ent-millhall"],
  ["ent-pack-1", "ent-packhouse"],
  ["ent-pack-2", "ent-packhouse"],
  ["ent-flt-01", "ent-warehouse"],
  ["ent-flt-02", "ent-warehouse"],
].forEach(([a, b]) => connections.push(C(a, "located_in", b, "human")));

/* monitors (from sensor seed) */
entities.forEach((e) => {
  if (e._monitors)
    connections.push(C(e.resource_id, "monitors", e._monitors, "human"));
  if ("_monitors" in e) delete e._monitors;
});

/* operates: employees → machines/vehicles */
[
  ["ent-emp-3301", "ent-kiln-2"],
  ["ent-emp-3302", "ent-kiln-1"],
  ["ent-emp-3303", "ent-kiln-2"],
  ["ent-emp-3305", "ent-cmill-1"],
  ["ent-emp-3306", "ent-cmill-2"],
  ["ent-emp-3313", "ent-trk-101"],
  ["ent-emp-3314", "ent-trk-103"],
  ["ent-emp-3315", "ent-trk-106"],
  ["ent-emp-3316", "ent-flt-01"],
  ["ent-emp-3309", "ent-pack-1"],
  ["ent-emp-3310", "ent-pack-2"],
  ["ent-emp-3323", "ent-exc-01"],
].forEach(([a, b]) => connections.push(C(a, "operates", b, "human")));

/* supplies */
[
  ["ent-sup-014", "ent-rmill-01"],
  ["ent-sup-022", "ent-kiln-1"],
  ["ent-sup-022", "ent-kiln-2"],
  ["ent-sup-031", "ent-cmill-1"],
  ["ent-sup-031", "ent-cmill-2"],
  ["ent-sup-009", "ent-cmill-2"],
  ["ent-sup-040", "ent-pack-1"],
  ["ent-sup-040", "ent-pack-2"],
  ["ent-sup-055", "ent-workshop"],
].forEach(([a, b]) => connections.push(C(a, "supplies", b, "human")));

/* project membership (connected_to_project) */
const opsMembers = [
  "ent-exc-01",
  "ent-exc-02",
  "ent-crush-01",
  "ent-rmill-01",
  "ent-preh-01",
  "ent-kiln-1",
  "ent-kiln-2",
  "ent-cool-01",
  "ent-cmill-1",
  "ent-cmill-2",
  "ent-silo-a",
  "ent-silo-b",
  "ent-silo-c",
  "ent-pack-1",
  "ent-pack-2",
  "ent-warehouse",
  "ent-millhall",
  "ent-packhouse",
  "ent-lab",
  "ent-trk-101",
  "ent-trk-102",
  "ent-trk-103",
  "ent-flt-01",
  "ent-batch-101",
  "ent-batch-102",
  "ent-batch-103",
  "ent-batch-108",
  "ent-sup-014",
  "ent-sup-022",
  "ent-emp-3301",
  "ent-emp-3302",
  "ent-emp-3305",
];
const iotMembers = entities
  .filter((e) => e.topic_id === "top-sensors")
  .map((e) => e.resource_id)
  .concat(["ent-office"]);
const energyMembers = [
  "ent-kiln-1",
  "ent-kiln-2",
  "ent-preh-01",
  "ent-cmill-1",
  "ent-cmill-2",
  "ent-sm-11",
  "ent-sm-01",
  "ent-sm-02",
  "ent-sup-022",
];
opsMembers.forEach((id) =>
  connections.push(C(id, "connected_to_project", "proj-ops", "system")),
);
iotMembers.forEach((id) =>
  connections.push(C(id, "connected_to_project", "proj-iot", "system")),
);
energyMembers.forEach((id) =>
  connections.push(C(id, "connected_to_project", "proj-energy", "system")),
);

/* ----------------------------- candidates ----------------------------- */
const candidates = [
  {
    candidate_id: "cand-1",
    source: "ent-sm-12",
    connection_type: "monitors",
    target: "ent-preh-01",
    confidence: 0.86,
    status: "pending",
    rationale:
      'Telemetry tag "preh_stage4_gas_t" correlates 0.97 with Preheater Tower duty cycles over the last 30 days.',
  },
  {
    candidate_id: "cand-2",
    source: "ent-emp-3307",
    connection_type: "operates",
    target: "ent-cmill-1",
    confidence: 0.74,
    status: "pending",
    rationale:
      'Shift roster area "Grinding" and mill-run operator initials match this employee on 14 of 16 runs.',
  },
  {
    candidate_id: "cand-3",
    source: "ent-trk-104",
    connection_type: "located_in",
    target: "ent-warehouse",
    confidence: 0.61,
    status: "pending",
    rationale:
      'GPS dwell time is 92% inside the warehouse geofence this month; vehicle status is "idle".',
  },
  {
    candidate_id: "cand-4",
    source: "ent-sup-055",
    connection_type: "supplies",
    target: "ent-cmill-2",
    confidence: 0.68,
    status: "pending",
    rationale:
      "Three open POs reference mill-2 girth gear spares under this supplier.",
  },
  {
    candidate_id: "cand-5",
    source: "ent-batch-108",
    connection_type: "produced_by",
    target: "ent-kiln-2",
    confidence: 0.9,
    status: "pending",
    rationale:
      "Batch id falls in a kiln-2 sequence gap; free-lime profile matches kiln-2 logs on the same date.",
  },
  {
    candidate_id: "cand-6",
    source: "ent-emp-3324",
    connection_type: "operates",
    target: "ent-exc-02",
    confidence: 0.71,
    status: "pending",
    rationale:
      "Quarry roster and excavator hour-meter logs align for shift B in the last two weeks.",
  },
];

export function buildSeed() {
  return {
    org: {
      name: "Mock Cement Factory",
      tagline: "Integrated clinker + grinding plant · 1.4 Mt/yr · 2 kiln lines",
    },
    projects: structuredClone(projects),
    topics: structuredClone(topics),
    entities: structuredClone(entities),
    connections: structuredClone(connections),
    candidates: structuredClone(candidates),
  };
}
