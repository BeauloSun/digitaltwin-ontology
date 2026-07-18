# Asset Attributions

`download/` holds the raw source assets (pruned to exactly what the pipeline uses, plus
licenses) and is committed so the repo is self-contained. `scripts/prepare-assets.mjs`
optimizes them into `public/models/` (also committed — teammates can run without any
prep step; re-run it only after changing `download/` or `asset/`).

## In use

| Asset | Source / Author | License | Used as |
| --- | --- | --- | --- |
| City Kit Industrial 1.0 (12 pieces) | [Kenney](https://kenney.nl) | CC0 | Office, mill hall, packing house, warehouse, canteen, QC lab, workshop, gate house, storehouse, substation, chimneys, water/fuel tanks |
| Factory Kit 3.0 (9 pieces) | [Kenney](https://kenney.nl) | CC0 | Cement mills, packer robot arms, conveyors, dock crane, cargo crates |
| Car pack (7 cars) | [Quaternius](https://quaternius.com) | CC0 | Parking-lot cars, crew van, security patrol car (OBJ → GLB via pipeline) |
| `excavator.glb` | Sketchfab download — **author/license to confirm** (assumed CC-BY; add credit line here) | CC-BY? | Quarry excavators |
| `forklift_with_rig.glb` | Sketchfab download — **author/license to confirm** | CC-BY? | Warehouse forklifts |
| `volvo truck.glb` | Sketchfab download — **author/license to confirm** | CC-BY? | Fleet trucks |
| `asset/company_logo.png` | Company-provided | internal | Favicon + topbar mark (squared by the pipeline) |

> **Owner action:** confirm the three Sketchfab models' pages and fill in author + license
> (CC-BY requires visible credit; replace the model if the license is non-commercial).

## Reviewed and removed (2026-07-19 cleanup)

Evaluated for the twin and deleted from `download/` as unusable or out of scope:
`rotary_kiln_lowpoly.glb` (mislabeled brick kit — kilns are procedural),
`cement_storage_tank_production_equipment.glb` (photogrammetry scan with baked ground — silos are procedural),
`corperate_office_building.glb` (glass high-rise, wrong scale),
`quarry_conveyor_system_kit.glb` (unassembled parts sprue),
Quaternius Modular Sci-Fi Factory (interior wall kit; re-download if a control-room
interior scene is ever built), and all unused Kenney kit pieces / duplicate FBX/OBJ formats.
