# Archived: Unwired Gateway Modules

**Date Archived:** 2026-12-22
**Reason:** Never imported by `gateway/server.py`, never deployed via a systemd unit, and (apart from `mesh_router.py`'s own standalone test) never covered by the test suite.
**Provenance Status:** Written, functional in isolation, but not part of the running gateway.

## Context
A code review of the gateway package found that 4 of its 9 files had no execution
path in the real system: `server.py` (the deployed FastAPI gateway daemon) only
imports `phenotypic_forecaster` and `noise_filter`. `telegram_notifier.py` is now
wired in directly (see `gateway/server.py::ingest_telemetry`) and deployable as its
own systemd unit (`gateway/systemd/beevil-telegram.service`), so it was kept in
`gateway/`. The three files below had neither path and are archived here:

1. `mesh_router.py` — BLE/LoRa multi-hop mesh topology router (41-byte `BeevilMesh`
   frame format, dedup, RSSI/SNR link graph). Leftover from the "Dual-Radio Hybrid"
   concept visible in the project's git history, which was superseded by the
   single-radio LoRa-only architecture documented in the current README. Several
   legacy docs under `docs/` (e.g. `VALIDATION_STATUS.md`) still describe this as
   "implemented and executed" — that claim was never true of the live gateway and
   should be corrected if those docs are revised.
2. `cusum_analytics.py` — a second, independent CUSUM implementation for the
   gateway side. The system's actual CUSUM detection runs on-node in
   `firmware/src/main.cpp::updateCUSUM()`; this gateway-side copy duplicated that
   logic with different constants (`target_mean=34.8`, `slack_k=0.3`,
   `threshold_h=2.5`, vs. the firmware's `34.82 / 0.15 / 1.20`) and was never
   called from anywhere, including its own tests.
3. `local_llm_advisor.py` — a rule-based (non-ML, per its own docstring) triage
   text generator. Never called from `server.py` or any endpoint.

## Policy
These files are preserved here for forensic auditability. If any of them is
revived, it must be (a) imported from `gateway/server.py` or given its own
systemd unit, and (b) covered by a test in `tests/`, before any documentation
describes it as part of the running system.
