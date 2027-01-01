"""
BEEVIL KNIEVEL - END-TO-END GATEWAY PIPELINE TEST
==================================================
Pytest Suite for Edge Gateway:
1. SQLite WAL Database Initialization & Schema
2. 100-Hive Overview & Detail Queries
3. Live Multi-Modal Edge Diagnostic & Anomaly Ingestion
4. Strict Pydantic Input Validation (HTTP 422 on bad/missing fields)
5. Alert Persistence & Hive State Updates
"""

import sys
import os
import json
import time
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

# Add repo root to path
REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from gateway.server import app, init_database
from gateway.lora_receiver import unpack_lora_payload, PAYLOAD_FORMAT, PAYLOAD_SIZE
import struct

@pytest.fixture(scope="module")
def client():
    init_database()
    with TestClient(app) as c:
        yield c

def test_dashboard_page_and_its_files(client):
    page = client.get("/")
    assert page.status_code == 200 and "text/html" in page.headers["content-type"]
    for path in ("/static/app.js", "/static/style.css"):
        assert path in page.text and client.get(path).status_code == 200
    assert client.get("/api/v1/status").json()["mode"] == "DEMO"


def test_new_gateway_has_no_invented_hives(tmp_path, monkeypatch):
    import gateway.server as server
    monkeypatch.setattr(server, "DB_PATH", tmp_path / "new.db")
    with TestClient(app) as c:
        assert c.get("/api/v1/hives").json() == {"count": 0, "hives": []}


def test_telemetry_ingest_nominal(client):
    payload = {
        "hive_id": 1,
        "brood_core_temp": 34.8,
        "frame_temps": [34.3, 33.8, 33.3, 32.8, 32.3],
        "humidity": 58.0,
        "voc_gas_res": 145.0,
        "co2_ppm": 1250.0,
        "weight_kg": 34.2,
        "lux": 45000.0,
        "tilt_deg": 0.5,
        "fft_bands": [0.1, 0.5, 0.7, 0.2, 0.1, 0.05, 0.02, 0.01]
    }
    resp = client.post("/api/v1/telemetry", json=payload)
    assert resp.status_code == 200, f"Failed: {resp.text}"
    data = resp.json()
    assert data["status"] == "SUCCESS"
    assert data["hive_id"] == 1
    assert data["alerts"] == []
    assert not {"diagnosis", "confidence", "decision_score"} & set(data)

def test_telemetry_ingest_anomalies(client):
    # Test 1: Theft / Knockdown
    theft_payload = {
        "hive_id": 2,
        "brood_core_temp": 34.8,
        "frame_temps": [34.0, 33.5, 33.0, 32.5, 32.0],
        "humidity": 55.0,
        "voc_gas_res": 140.0,
        "co2_ppm": 1200.0,
        "weight_kg": 30.0,
        "lux": 1000.0,
        "tilt_deg": 35.0, # TILT > 15 deg
        "fft_bands": [0.1, 0.2, 0.3, 0.1, 0.1, 0.05, 0.02, 0.01]
    }
    resp = client.post("/api/v1/telemetry", json=theft_payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["alerts"] == ["TILTED"]

    # Test 2: Thermal Stress
    cold_payload = {
        "hive_id": 3,
        "brood_core_temp": 28.0, # Core chill
        "frame_temps": [27.5, 27.0, 26.5, 26.0, 25.5],
        "humidity": 70.0,
        "voc_gas_res": 120.0,
        "co2_ppm": 1100.0,
        "weight_kg": 32.0,
        "lux": 20000.0,
        "tilt_deg": 1.0,
        "fft_bands": [0.1, 0.2, 0.3, 0.1, 0.1, 0.05, 0.02, 0.01]
    }
    resp = client.post("/api/v1/telemetry", json=cold_payload)
    assert resp.status_code == 200
    assert resp.json()["alerts"] == ["NEST_COOL"]

def test_telemetry_strict_validation(client):
    """Verifies that missing or invalid telemetry yields HTTP 422 Unprocessable Entity."""
    # Missing brood_core_temp
    bad_payload = {
        "hive_id": 1,
        "frame_temps": [34.0, 33.5, 33.0, 32.5, 32.0],
        "humidity": 55.0,
        "voc_gas_res": 140.0,
        "co2_ppm": 1200.0,
        "weight_kg": 30.0,
        "lux": 1000.0,
        "fft_bands": [0.1, 0.2, 0.3, 0.1, 0.1, 0.05, 0.02, 0.01]
    }
    resp = client.post("/api/v1/telemetry", json=bad_payload)
    assert resp.status_code == 422

    # Wrong number of FFT bands (7 instead of 8)
    bad_fft_payload = {
        "hive_id": 1,
        "brood_core_temp": 34.8,
        "frame_temps": [34.0, 33.5, 33.0, 32.5, 32.0],
        "humidity": 55.0,
        "voc_gas_res": 140.0,
        "co2_ppm": 1200.0,
        "weight_kg": 30.0,
        "lux": 1000.0,
        "tilt_deg": 0.0,
        "fft_bands": [0.1, 0.2, 0.3, 0.1, 0.1, 0.05, 0.02] # only 7 items
    }
    resp = client.post("/api/v1/telemetry", json=bad_fft_payload)
    assert resp.status_code == 422

def test_hive_detail_and_alerts(client):
    # Hive detail for hive #2 (tamper alert)
    resp = client.get("/api/v1/hives/2")
    assert resp.status_code == 200
    data = resp.json()
    assert data["hive"]["status"] == "CRITICAL"
    assert len(data["recent_telemetry"]) > 0

    # System-wide alerts
    resp = client.get("/api/v1/alerts")
    assert resp.status_code == 200
    alerts = resp.json().get("alerts", [])
    assert len(alerts) >= 1
    assert any(a["alert_type"] == "TILTED" for a in alerts)

def test_lora_binary_unpacking_and_gateway_e2e(client):
    """Verifies that 33-byte radio packets unpack accurately and ingest into FastAPI."""
    assert PAYLOAD_SIZE == 33, f"Expected 33 bytes, got {PAYLOAD_SIZE}"

    # Pack a 33-byte simulated packet
    hive_id = 7
    raw_packet = struct.pack(
        PAYLOAD_FORMAT,
        hive_id,
        3485,                              # 34.85 C
        3450, 3420, 3390, 3360, 3330,      # 5 frame temps
        5850,                              # 58.5% RH
        1420,                              # 142.0 kOhm
        1180,                              # 1180 ppm
        3350,                              # 33.50 kg
        42000,                             # 42000 lux
        0,                                 # 0 deg tilt
        25, 128, 178, 51, 25, 13, 5, 2     # 8 FFT bands
    )
    assert len(raw_packet) == 33

    # Unpack via daemon function
    telemetry_dict = unpack_lora_payload(raw_packet)
    assert telemetry_dict is not None
    assert telemetry_dict["hive_id"] == 7
    assert telemetry_dict["brood_core_temp"] == 34.85
    assert len(telemetry_dict["frame_temps"]) == 5
    assert telemetry_dict["humidity"] == 58.5
    assert telemetry_dict["voc_gas_res"] == 142.0
    assert telemetry_dict["co2_ppm"] == 1180.0
    assert telemetry_dict["weight_kg"] == 33.5
    assert len(telemetry_dict["fft_bands"]) == 8

    # Reject malformed packet lengths
    assert unpack_lora_payload(raw_packet[:30]) is None
    assert unpack_lora_payload(raw_packet + b"\x00") is None

    # Ingest unpacked dictionary into FastAPI Gateway
    resp = client.post("/api/v1/telemetry", json=telemetry_dict)
    assert resp.status_code == 200
    res_data = resp.json()
    assert res_data["status"] == "SUCCESS"
    assert res_data["hive_id"] == 7

def test_frame_v2_and_alert_flag_isolation(client):
    """Verifies Frame v2 36-byte packing, seq counter, and dedicated flags without alert collision."""
    from gateway.beevil_spec import (
        PAYLOAD_V2_FORMAT, PAYLOAD_V2_SIZE,
        PAYLOAD_V1_FORMAT, PAYLOAD_V1_SIZE,
        ALERT_FLAG_BROOD_COOLING
    )

    # 1. Construct 36-byte v2 frame with the cooling flag (0x80) and normal tilt (2 deg)
    v2_frame = struct.pack(
        PAYLOAD_V2_FORMAT,
        15,                 # hive_id
        101,                # seq counter
        3450,               # core_temp 34.50 C
        3400, 3410, 3420, 3390, 3380, # 5 frame temps
        6000,               # humidity 60.00%
        1500,               # voc 150.0 kohm
        850,                # co2 850 ppm
        2850,               # weight 28.50 kg
        25000,              # lux 25000
        2,                  # tilt_deg strictly 2 deg (normal)
        ALERT_FLAG_BROOD_COOLING, # flags = 0x80
        10, 20, 30, 40, 50, 60, 70, 80 # 8 FFT bands
    )
    assert len(v2_frame) == 36 == PAYLOAD_V2_SIZE

    # Unpack
    unpacked = unpack_lora_payload(v2_frame)
    assert unpacked is not None
    assert unpacked["hive_id"] == 15
    assert unpacked["seq"] == 101
    assert unpacked["version"] == 2
    assert unpacked["tilt_deg"] == 2.0  # Preserved! Not corrupted to 130 degrees!
    assert unpacked["flags"] == 0x80

    # Post to FastAPI gateway
    resp = client.post("/api/v1/telemetry", json=unpacked)
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "SUCCESS"
    assert data["alerts"] == ["NEST_COOLING"]  # named after what was measured, not after a cause

    # 2. Test legacy v1 frame with bit-packed collision (tilt = 2 | 0x80 = 130)
    # unpack_lora_payload should separate it into clean_tilt=2 and flags=0x80
    v1_collided_frame = struct.pack(
        PAYLOAD_V1_FORMAT,
        16,                 # hive_id
        3450,               # core_temp
        3400, 3410, 3420, 3390, 3380, # frame temps
        6000,               # humidity
        1500,               # voc
        850,                # co2
        2850,               # weight
        25000,              # lux
        2 | 0x80,           # legacy collided tilt = 130
        10, 20, 30, 40, 50, 60, 70, 80 # 8 FFT bands
    )
    assert len(v1_collided_frame) == 33 == PAYLOAD_V1_SIZE

    unpacked_v1 = unpack_lora_payload(v1_collided_frame)
    assert unpacked_v1 is not None
    assert unpacked_v1["hive_id"] == 16
    assert unpacked_v1["tilt_deg"] == 2.0  # Cleaned!
    assert unpacked_v1["flags"] == 0x80

    # Ingest legacy frame: MUST succeed and NOT trigger HTTP 422
    resp_v1 = client.post("/api/v1/telemetry", json=unpacked_v1)
    assert resp_v1.status_code == 200
    assert resp_v1.json()["alerts"] == ["NEST_COOLING"]


def test_sentinel_unconnected_sensor_preservation(client):
    """Verifies that disconnected/unpopulated sensors (sentinel -9999 / 0xFFFF) unpack to None, not fabricated numbers."""
    from gateway.beevil_spec import PAYLOAD_V2_FORMAT, PAYLOAD_V2_SIZE

    # All sensors disconnected (-9999, 0xFFFF, 255)
    sentinel_frame = struct.pack(
        PAYLOAD_V2_FORMAT,
        22,                 # hive_id
        1,                  # seq
        -9999,              # brood_core_temp disconnected
        -9999, -9999, -9999, -9999, -9999, # 5 frame temps disconnected
        65535,              # humidity disconnected
        65535,              # voc disconnected
        65535,              # co2 disconnected
        65535,              # weight disconnected
        65535,              # lux disconnected
        255,                # tilt disconnected
        0x00,               # flags
        0, 0, 0, 0, 0, 0, 0, 0 # 8 FFT bands
    )
    assert len(sentinel_frame) == PAYLOAD_V2_SIZE

    unpacked = unpack_lora_payload(sentinel_frame)
    assert unpacked is not None
    assert unpacked["brood_core_temp"] is None
    assert all(t is None for t in unpacked["frame_temps"])
    assert unpacked["humidity"] is None
    assert unpacked["voc_gas_res"] is None
    assert unpacked["co2_ppm"] is None
    assert unpacked["weight_kg"] is None
    assert unpacked["lux"] is None
    assert unpacked["tilt_deg"] is None

    # Ingestion into gateway API must succeed and not crash
    resp = client.post("/api/v1/telemetry", json=unpacked)
    assert resp.status_code == 200
    res_data = resp.json()
    assert res_data["status"] == "SUCCESS"
    assert res_data["hive_id"] == 22

