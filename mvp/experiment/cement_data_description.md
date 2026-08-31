# Cement dataset — data description

**Mock Cement Factory** — an integrated clinker and grinding plant, 1.4 Mt/yr, two kiln lines.

This is one of two datasets for the ontology connection experiment. Your job is to build the
relationship layer from what is described below. Nothing here tells you what the relationships
are — that is the exercise.

---

## 1. What you are given

| | |
|---|---|
| Entities | **1,532** across 15 topics |
| Source systems | **11 schemas, 31 tables, 2.71M rows** |
| History | **2024-08-01 → 2026-07-31**, as-of date **2026-08-01** |
| Documents | **1,400** (free text and scanned pages in MinIO) |
| Business connections at hand-off | **zero** — building them is the exercise |

Two layers:

- **`manju` / `topic_data`** — the entity layer. Already modelled and schema-reviewed, as if the
  client had onboarded their systems. Read it through the API (`/api/v1/...`), not by querying
  `topic_data` directly: physical tables there use opaque names (`topic_<hash>`, columns
  `p_0001`…) because that is the product's storage contract.
- **`source_cement_*`** — the raw source systems, read-only. This is where the evidence lives.

---

## 2. The entity layer

### Projects (5)

`proj-ops` Plant Operations · `proj-iot` Sensor & Telemetry · `proj-energy` Energy & Emissions ·
`proj-logistics` Logistics & Delivery · `proj-commercial` Commercial & Accounts

Projects are **empty containers** at hand-off. Nothing is a member of anything yet.

### Topics (15)

| Topic id | Name | Entities | What it holds |
|---|---|---:|---|
| `top-machinery` | Machinery | 120 | Kilns, mills, crushers, conveyors, fans, filters |
| `top-buildings` | Buildings & Areas | 30 | Silos, mill hall, packing house, workshop, offices |
| `top-vehicles` | Vehicles | 95 | Bulk tankers, flatbeds, forklifts, excavators, vans |
| `top-sensors` | Sensors | 260 | Thermocouples, pressure, vibration, flow, gas, power |
| `top-scale` | Weighbridges & Scales | 14 | Weighbridges, with calibration state |
| `top-employees` | Employees | ~380 | Operators, technicians, drivers, QC analysts |
| `top-suppliers` | Suppliers | ~85 | Raw-material and consumable providers |
| `top-batches` | Production Batches | 180 | Clinker/cement batches with grade and QC status |
| `top-client` | Clients | ~120 | Cement buyers |
| `top-site` | Construction Sites | 95 | Delivery destinations, with coordinates |
| `top-delivery` | Delivery Schedules | 60 | Planned deliveries |
| `top-maintenance` | Maintenance Schedules | 45 | Preventive maintenance plans |
| `top-driver-shift` | Driver Schedules | 8 | Shift patterns |
| `top-costcentre` | Accounting Records | 8 | Cost centres |
| `top-logistics` | Logistics | 1 | Container topic for sites and deliveries |

Entity counts for suppliers, clients and employees include **duplicate records** (see §5).

The 44 entity IDs bound by the 3D Digital Twin (`ent-kiln-1`, `ent-cmill-1`, `ent-trk-101`,
`ent-sm-01`…) are preserved from the original demo, so the twin view still works.

---

## 3. Source systems

All tables carry `run_date`; telemetry also carries `run_ts`.

### `source_cement_assets` — asset registry

| Table | Rows | Columns |
|---|---:|---|
| `as_machine` | 120 | asset_id, asset_label, machine_type, manufacturer, model_number, area_code, commissioned_on, rated_capacity_tph, power_rating_kw, status, building_code, run_date |
| `as_building` | 30 | building_code, building_name, building_type, floor_area_m2, built_year, area_code, run_date |
| `as_asset_transfer` | 240 | transfer_id, asset_id, from_area, to_area, transferred_on, run_date |

### `source_cement_sensors` — instrumentation and telemetry

| Table | Rows | Columns |
|---|---:|---|
| `sn_sensor` | 260 | sensor_id, sensor_tag, sensor_type, measurement, unit, attached_asset_label, installed_on, sample_interval_minutes, status, run_date |
| `sn_reading` | **1,049,160** | reading_id, sensor_id, run_ts, run_date, value, unit, quality_flag |
| `sn_fault` | 90 | fault_id, sensor_id, started_on, ended_on, fault_type, reported_by, run_date |

### `source_cement_gps` — vehicle telematics

| Table | Rows | Columns |
|---|---:|---|
| `gps_trip` | 24,000 | trip_id, vehicle_id, started_ts, ended_ts, distance_km, origin_label, destination_label, destination_lat, destination_lon, run_date |
| `gps_ping` | **1,458,209** | ping_id, trip_id, vehicle_id, run_ts, run_date, latitude, longitude, speed_kph, heading_deg |

### `source_cement_scale` — weighbridge

| Table | Rows | Columns |
|---|---:|---|
| `wb_ticket` | 93,000 | ticket_id, scale_ref, vehicle_plate, fleet_number, driver_name, batch_ref, site_ref, gross_weight_kg, tare_weight_kg, net_weight_tonnes, manual_entry_flag, entered_by, run_ts, run_date |
| `wb_calibration` | 56 | calibration_id, scale_ref, calibrated_on, certificate_ref, deviation_pct, technician_name, run_date |

### `source_cement_fleet` — fleet management

| Table | Rows | Columns |
|---|---:|---|
| `fl_vehicle` | 95 | vehicle_id, fleet_number, registration_plate, make_model, capacity_tonnes, acquired_on, odometer_km, status, depot_building_code, run_date |
| `fl_assignment` | 2,400 | assignment_id, vehicle_id, driver_employee_number, valid_from, valid_to, run_date |
| `fl_service_record` | 1,800 | service_id, vehicle_id, serviced_on, service_type, cost_amount, workshop_note, run_date |

### `source_cement_kiln` — kiln control

| Table | Rows | Columns |
|---|---:|---|
| `kl_run_log` | 4,380 | run_id, line_label, run_date, run_ts, shift, feed_rate_tph, fuel_rate_tph, kiln_speed_rpm, batch_ref, operator_initials |
| `kl_stoppage` | 89 | stoppage_id, line_label, started_ts, ended_ts, reason_code, reason_text, run_date |
| `kl_shift_handover` | 480 | handover_id, run_date, shift, line_label, author_initials, note_text, document_key |

### `source_cement_maint` — maintenance / CMMS

| Table | Rows | Columns |
|---|---:|---|
| `mt_work_order` | 9,000 | work_order_id, asset_reference, raised_on, completed_on, order_type, priority, technician_employee_number, labour_hours, status, cost_centre, run_date |
| `mt_schedule` | 45 | schedule_id, asset_reference, maintenance_type, interval_days, last_performed_on, next_due_on, responsible_employee_number, run_date |
| `mt_part_usage` | 14,000 | usage_id, work_order_id, part_code, part_description, quantity, supplier_code, unit_cost, run_date |

### `source_cement_hr` — HR and rostering

| Table | Rows | Columns |
|---|---:|---|
| `hr_employee` | 380 | employee_number, employee_name, job_title, department, hired_on, terminated_on, employment_status, manager_employee_number, run_date |
| `hr_assignment` | 380 | assignment_id, employee_number, building_code, area_code, valid_from, run_date |
| `hr_shift_roster` | 522 | roster_id, employee_number, shift_date, shift_pattern, area_code, asset_label, run_date |
| `hr_absence` | 2,600 | absence_id, employee_number, absent_from, absent_to, absence_type, approved_by, run_date |

### `source_cement_supply` — procurement

| Table | Rows | Columns |
|---|---:|---|
| `sp_supplier` | 85 | supplier_code, supplier_name, trading_name, material, country, payment_terms_days, contact_name, contact_phone, run_date |
| `sp_purchase_order` | 4,200 | po_number, supplier_code, ordered_on, material, quantity_tonnes, unit_price, currency, status, run_date |
| `sp_delivery_receipt` | 3,553 | receipt_id, po_number, supplier_code, received_on, quantity_tonnes, batch_ref, received_by, run_date |

### `source_cement_quality` — QC laboratory

| Table | Rows | Columns |
|---|---:|---|
| `qc_batch` | 180 | batch_ref, product_grade, produced_on, quantity_tonnes, source_line, clinker_factor, qc_status, run_date |
| `qc_test_result` | 900 | result_id, batch_ref, test_code, tested_on, value, unit, pass_fail, analyst_employee_number, run_date |

### `source_cement_finance` — accounting

| Table | Rows | Columns |
|---|---:|---|
| `fi_cost_centre` | 8 | cost_centre_code, account_name, account_type, owner_department, annual_budget, run_date |
| `fi_journal_entry` | 28,000 | journal_id, run_date, cost_centre_code, reference, description, debit_amount, credit_amount, currency |
| `fi_client_invoice` | 9,600 | invoice_id, client_account_ref, site_ref, issued_on, due_on, net_amount, vat_amount, currency, status, run_date |

---

## 4. Documents

**1,400 documents**, indexed in `documents/index.jsonl` and stored in MinIO. Roughly **40% of the
evidence in this dataset exists only in free text** — the highest share of the two datasets.

| Kind | Count | Form |
|---|---:|---|
| Shift handover notes | ~480 | text |
| Technician work-order notes | ~380 | text |
| QC deviation reports | ~190 | 40% scanned |
| Delivery notes / signed PODs | ~180 | scanned |
| Supplier contracts | ~120 | 70% scanned |
| Calibration certificates | ~50 | scanned |

**Scanned documents are real images** — skewed, unevenly lit, grainy, with dust specks and fold
marks. Each ships an OCR transcript (`*.ocr.txt`) containing realistic character confusions
(`Kiln Line 1` → `Kiln L,ne 1`). There is no clean transcript. Entities carry an excerpt plus the
object key; the full content lives only in the object store.

`kl_shift_handover.note_text` holds only the **excerpt**; the full note is in the document.

---

## 5. How the data is deliberately dirty

Every defect below was injected on purpose. Rates are for the `medium` tier.

### Record-level (at most 10% of rows in any table carry a defect, clustered not sprinkled)

| Defect | Rate | Where it shows up |
|---|---:|---|
| Conflicting value across systems | 2.0% | Names, dates and amounts disagree between systems |
| Missing value | 2.0% | `null`, empty, `N/A`, `UNKNOWN`, `-` |
| Dangling / typo'd foreign key | 1.5% | Points at nothing, or at a wrong-but-existing row |
| Stale record | 2.0% | Decommissioned machine still `running`, leaver still rostered |
| Plausible-but-wrong value | 1.0% | Right shape, wrong content — the hardest class |
| Orphan / test / migration junk | 1.0% | `TEST CUSTOMER 01`, `zzz_delete_me`, `1900-01-01` |
| Fact only in free text | 2.0% | Stated in a note but in no column |
| Within-system format anomaly | 0.5% | Hand-entered oddity inside an otherwise consistent system |

### Identity-level (measured per entity, separate budget)

| Defect | Rate |
|---|---:|
| Duplicate entity under a name variant | **5%** — `Ferro Supplies` / `FERRO SUPPLIES` / `Ferro Supplles` |
| Same party under a different ID scheme | 5% |

### Cement-specific physical mess

- **GPS latency and inconsistent coordinates.** Ping timestamps drift up to 90 s from the true
  fix; ~2% of pings drop out entirely (tunnels, yard), ~3% repeat a stale coordinate or jump
  off-route.
- **Hardware breakdown.** Sensors flatline, drop out or spike for hours or days.
  **About 30% of real outages were never logged** in `sn_fault` at all.
- **Sensor drift.** Baselines drift slowly over the two-year window.
- **Weighbridge inaccuracy.** ~3% of tickets have a null or implausible `net_weight_tonnes`;
  when re-keyed by hand, `manual_entry_flag = 'Y'` and `entered_by` is set.
- **Calibration drift.** Scale readings are biased between `wb_calibration` dates.

### The naming problem

The same physical asset is spelled differently by each system. A kiln is `Kiln Line 1` in the
asset registry, `KILN-LINE-1` in one place and `KL1` in another. Sensors reference assets by
label, not by id. Work orders reference them by a third form. Employees appear as an
`employee_number` in HR, as initials on shift handovers, and as free-text names in technician
notes.

### Systemic, not a defect

Each source system is internally consistent but disagrees with its neighbours: dates are ISO in
some systems, `DD/MM/YYYY` or `YYYYMMDD` in others; amounts are major units in most and **minor
units (pence)** in `source_cement_scale` and `source_cement_finance`; names are
`Given Surname` in some and `SURNAME, Given` in others. Learn it once per system.

### What you are not expected to find

For about **1% of the true relationships, noise destroyed every trace**. They are genuinely
underivable. You are not penalised for missing them.

---

## 6. Working with this dataset

Read `../experiment/README.md` for the rules that apply to both scenarios — in particular the
sealed reference graph, which is off limits.

The UI's **Digital Twin**, **Sphere** and **Explorer** views all work for this scenario.
