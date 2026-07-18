# Asset Attributions

Raw packs live in `download/` (git-ignored); the pipeline (`scripts/prepare-assets.mjs`)
optimizes them into `public/models/` (also git-ignored).

## In use

| Asset | Source / Author | License | Used as |
| --- | --- | --- | --- |
| City Kit Industrial 1.0 | [Kenney](https://kenney.nl) | CC0 | Campus & production buildings (office, mill hall, packing house, warehouse, canteen, lab, workshop, gate house, chimney, water tank) |
| Factory Kit 3.0 | [Kenney](https://kenney.nl) | CC0 | Cement mills (machines), packer robot arms, conveyors |
| Car pack | [Quaternius](https://quaternius.com) | CC0 | Parking-lot cars, crew van (OBJ → GLB via pipeline) |
| `excavator.glb` | Sketchfab download — **author/license to confirm** (assumed CC-BY; add credit line here) | CC-BY? | Quarry excavators |
| `forklift_with_rig.glb` | Sketchfab download — **author/license to confirm** | CC-BY? | Warehouse forklifts |
| `volvo truck.glb` | Sketchfab download — **author/license to confirm** | CC-BY? | Fleet trucks |

> **Owner action:** confirm the three Sketchfab models' pages and fill in author + license
> (CC-BY requires visible credit; replace the model if the license is non-commercial).

## Downloaded but not used (kept in `download/` for future work)

- `rotary_kiln_lowpoly.glb` — turned out to be a brick construction kit; the rotary kilns are procedural.
- `cement_storage_tank_production_equipment.glb` — photogrammetry scan with baked-in ground; silos are procedural.
- `corperate_office_building.glb` — glass high-rise, out of scale for the campus.
- `quarry_conveyor_system_kit.glb` — unassembled parts sprue.
- Quaternius **Ultimate Modular Sci-Fi pack** (CC0) — interior wall kit; reserved for a future control-room interior scene.
