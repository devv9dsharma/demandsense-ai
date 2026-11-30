# Recovery checkpoint

Status as of 2026-11-30 IST: implementation and local release acceptance verified.

| Milestone | State | Evidence |
| --- | --- | --- |
| Fixture and baseline | Verified | `make baseline PROFILE=tiny` and independent CLI lag oracle |
| Core integration | Verified | Tiny, default, large and high-shortage manifests |
| Evaluation and failure tests | Verified | `make accept`, 26 pytest cases and artifact reconciliation |
| Clean reproduction and demo | Verified | Two byte-identical default runs, loopback HTTP and desktop/mobile Chrome QA |
| Documentation and claim audit | Verified | README, design diagrams, interview guide, resume bullets and evidence snapshots |

## Fixture and executable baseline

- Read the contract, project instructions and coordinator-owned root tracker. Project status is recorded here for the coordinator.
- Added the project commands, isolated environment lock, deterministic generator, validated CSV loader, baseline CLI and first integration test.
- `make baseline PROFILE=tiny` generated 504 rows for six series and scored 42 observed-sales targets at 7.214285714285714 MAE. `make test` passed the CLI integration test after replacing a draft expected value with an independent CSV-based oracle.
- Tiny CSV SHA-256 is `ca509d30064b60e48eeb6d4bb04bef31f2db9af16b273b1625555dfe053361b2`. Default execution lacked PyPI access. The locked wheel download used the approved execution path.

## Forecast, policy evaluation and failure tests

- Added expanding-window boosting, chronological calibration, paired inventory replay, hashed run bundles and the offline dashboard in `demandsense/` and `dashboard/`. Added the acceptance runner and tests for calendar validation, lags, zero demand, residual timing, stale inputs, order arrival and conservation.
- An intermediate `make accept` passed 26 tests, two identical default runs and the local demo smoke. Default execution denied loopback binds. The approved loopback execution path passed.
- The sensitivity rerun confirmed the default cost advantage reverses at a 25.00 per-unit shortage cost. The separate large profile exercised 28,000 input rows. [Sensitivity evidence](docs/evidence/shortage-25-manifest.json), [Large-run evidence](docs/evidence/large-manifest.json)

## Clean reproduction and browser QA

- A temporary source-only copy installed every locked wheel in a fresh `.venv` with `make setup PIP_FLAGS='--no-index --find-links <local-wheelhouse>'`. `pip check` reported no broken requirements. Verified the tiny baseline, custom seed and calendar, plus the default, tiny, large and high-shortage reproductions from that copy.
- Clean `make accept` passed all **26** tests. Two empty-output default reproductions returned `eea079cb74d087c55008edc5`. All 10 files matched byte for byte. Each run used one compute thread. The elapsed times were 4.45 s and 4.51 s, maximum observed RSS was 256,999,424 bytes, and one complete output used 2,971,053 bytes. [Acceptance receipt](docs/evidence/default-acceptance.json)
- Clean `make demo` and `make demo PORT=8870` served the default run. Chrome 158 QA verified forecast rendering, store/SKU/week selection, inventory navigation, the 56-day series ledger, and the mobile layout. The screenshots were inspected at desktop and mobile widths. [Browser receipt](docs/evidence/browser.json), [Forecast](docs/demo/forecast.png), [Inventory](docs/demo/inventory.png), [Mobile](docs/demo/mobile.png)
- Default WAPE was 33.56% versus 52.24% seasonal naive over 2,688 targets. Forecast-based simulated cost was 17,268.50 versus 39,162.00 fixed, with fill of 94.33% versus 97.17%. The README reports the paired service loss, synthetic-data limits and policy attribution limits. [Default manifest](docs/evidence/default-manifest.json)

## Local handoff

- The initial Git whitespace check caught a trailing blank line. Removed it, reran full acceptance and browser QA, and regenerated the source-linked evidence. Forecast and inventory ledgers retained identical hashes.
- Finalized the README, architecture diagrams, interview guide, resume evidence and screenshot set. The implementation and handoff files belong to a standalone Git repository inside this project. Generated fixtures, full ledgers, wheelhouse and virtual environment are ignored.
- Recreate the default run with `make reproduce`, then start `make demo`. Use `make accept` for the complete verification. Publication status is unpublished and awaits separate authorization.
