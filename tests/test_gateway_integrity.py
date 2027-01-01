"""
Gateway integrity tests
=======================
These tests pin down cross-tier behaviour between the node firmware and the gateway:

* Sound never raises an alert, with or without a microphone. An earlier version called a hive
  queenless or about to swarm from one frequency band.
* The Frame v2 sequence counter is used to drop retransmissions and to measure delivery.
* A database created by an older gateway (sensor columns NOT NULL) is migrated in place.
* A hive whose latest frame carries sentinels must still be viewable (it used to return HTTP 500).

Every test uses its own temporary database; none touches gateway/beevil_telemetry.db.
"""

import json
import sqlite3
import struct

import pytest
from fastapi.testclient import TestClient

from gateway import lora_receiver, server
from gateway.beevil_spec import PAYLOAD_V1_FORMAT, PAYLOAD_V2_FORMAT
from gateway.lora_receiver import unpack_lora_payload

NO_MIC = (0,) * 8
# uint8 bands as sent on the air; /255 gives the 0..1 fractions the rule engine uses.
# Index 2 (queen band) = 5/255 = 0.02 < 0.18, index 4 (swarm band) = 60/255 = 0.24 < 0.65.
LOW_QUEEN_BAND = (40, 60, 5, 50, 60, 40, 30, 20)


def v2_frame(hive=1, seq=1, brood=3480, co2=0xFFFF, tilt=0xFF, flags=0, bands=NO_MIC):
    """Frame v2 exactly as the current firmware would send it: only the sensors that are fitted
    carry values, everything else is a sentinel."""
    return struct.pack(
        PAYLOAD_V2_FORMAT, hive, seq, brood,
        -9999, -9999, -9999, -9999, -9999,           # DS18B20 grid not fitted
        0xFFFF, 0xFFFF, co2, 0xFFFF, 0xFFFF,         # humidity, VOC, CO2, weight, lux
        tilt, flags, *bands,
    )


def v1_frame(hive=1, brood=3480, bands=NO_MIC):
    return struct.pack(
        PAYLOAD_V1_FORMAT, hive, brood,
        -9999, -9999, -9999, -9999, -9999,
        0xFFFF, 0xFFFF, 0xFFFF, 0xFFFF, 0xFFFF,
        0xFF, *bands,
    )


def post(client, **kwargs):
    return client.post("/api/v1/telemetry", json=unpack_lora_payload(v2_frame(**kwargs)))


def count(sql, *args):
    conn = server.get_db()
    try:
        return conn.execute(sql, args).fetchone()[0]
    finally:
        conn.close()


@pytest.fixture
def live_client(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "DB_PATH", tmp_path / "live.db")
    monkeypatch.setattr(server, "BEEVIL_DEMO_MODE", False)
    monkeypatch.setattr(server, "BEEVIL_API_KEY", "test-key")
    monkeypatch.setattr(server, "BEEVIL_VIEW_PASSWORD", "test-password")
    with TestClient(server.app, headers={"X-API-Key": "test-key"}) as client:
        assert client.post("/api/v1/login", json={"password": "test-password"}).status_code == 200
        yield client


@pytest.fixture
def demo_client(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "DB_PATH", tmp_path / "demo.db")
    monkeypatch.setattr(server, "BEEVIL_DEMO_MODE", True)
    with TestClient(server.app) as client:
        yield client


# ---------------------------------------------------------------------------
# Alerts come from measured values only
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("bands", [NO_MIC, LOW_QUEEN_BAND, (0, 0, 0, 0, 255, 0, 0, 0)])
def test_sound_never_raises_an_alert(live_client, bands):
    assert post(live_client, bands=bands).json()["alerts"] == []
    assert count("SELECT COUNT(*) FROM alerts") == 0


def test_cool_nest_and_co2_raise_alerts_without_audio(live_client):
    assert post(live_client, seq=1, brood=2900).json()["alerts"] == ["NEST_COOL"]
    assert post(live_client, hive=2, co2=3500).json()["alerts"] == ["HIGH_CO2"]


# ---------------------------------------------------------------------------
# Sequence counter: duplicates, gaps, wrap-around, reboot
# ---------------------------------------------------------------------------
def test_duplicate_sequence_is_acknowledged_but_not_stored(live_client):
    assert post(live_client, seq=5).json()["status"] == "SUCCESS"
    again = post(live_client, seq=5).json()
    assert again["status"] == "DUPLICATE"
    assert count("SELECT COUNT(*) FROM telemetry") == 1
    assert live_client.get("/api/v1/hives/1/link").json()["frames_duplicate"] == 1


def test_late_frame_just_behind_the_last_one_is_dropped(live_client):
    post(live_client, seq=100)
    assert post(live_client, seq=97).json()["status"] == "DUPLICATE"
    assert count("SELECT COUNT(*) FROM telemetry") == 1


def test_sequence_gap_is_counted_and_gives_a_delivery_ratio(live_client):
    post(live_client, seq=1)
    body = post(live_client, seq=4).json()  # frames 2 and 3 never arrived
    assert body["seq_state"] == "GAP" and body["frames_missed"] == 2
    link = live_client.get("/api/v1/hives/1/link").json()
    assert link["frames_accepted"] == 2 and link["frames_missed_est"] == 2
    assert link["delivery_ratio_est"] == 0.5


def test_sequence_wraparound_is_not_a_gap(live_client):
    post(live_client, seq=65535)
    body = post(live_client, seq=0).json()
    assert body["seq_state"] == "OK" and body["frames_missed"] == 0


def test_node_reboot_restarts_the_counter_without_a_blackout(live_client):
    post(live_client, seq=500)
    assert post(live_client, seq=0).json()["seq_state"] == "RESET"
    assert post(live_client, seq=1).json()["seq_state"] == "OK"
    assert live_client.get("/api/v1/hives/1/link").json()["seq_resets"] == 1
    assert count("SELECT COUNT(*) FROM telemetry") == 3


def test_unsequenced_frames_are_never_deduplicated(live_client):
    legacy = unpack_lora_payload(v2_frame())
    legacy.pop("seq")  # API callers and v1 frames carry no counter
    for _ in range(2):
        assert live_client.post("/api/v1/telemetry", json=legacy).json()["status"] == "SUCCESS"
    assert count("SELECT COUNT(*) FROM telemetry") == 2


def test_v1_frames_carry_no_sequence_number():
    parsed = unpack_lora_payload(v1_frame())
    assert parsed["version"] == 1 and parsed["seq"] is None


def test_link_endpoint_is_404_before_any_sequenced_frame(live_client):
    assert live_client.get("/api/v1/hives/42/link").status_code == 404


def test_receiver_treats_a_duplicate_ack_as_delivered(monkeypatch):
    class FakeResponse:
        status = 200
        def read(self):
            return json.dumps({"status": "DUPLICATE", "seq_state": "DUPLICATE"}).encode()
        def __enter__(self):
            return self
        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(lora_receiver.urllib.request, "urlopen", lambda *a, **k: FakeResponse())
    assert lora_receiver.forward_to_gateway_api({"hive_id": 1, "seq": 9}) is True


# ---------------------------------------------------------------------------
# Missing sensors must never break the API
# ---------------------------------------------------------------------------
def test_hive_detail_survives_a_frame_with_missing_sensors(demo_client):
    assert post(demo_client, hive=7).status_code == 200
    r = demo_client.get("/api/v1/hives/7")
    assert r.status_code == 200
    assert set(r.json()) == {"hive", "recent_telemetry", "recent_alerts"}  # no invented forecasts


# ---------------------------------------------------------------------------
# Schema migration for databases created by older gateways
# ---------------------------------------------------------------------------
OLD_DATABASE = """
CREATE TABLE hives (hive_id INTEGER PRIMARY KEY, name TEXT NOT NULL, location TEXT NOT NULL, queen_age_months INTEGER DEFAULT 6,
  installation_date TEXT NOT NULL, tare_weight_kg REAL DEFAULT 22.5, status TEXT DEFAULT 'HEALTHY', last_seen_epoch INTEGER DEFAULT 0,
  last_health_score REAL DEFAULT 98.5);
CREATE TABLE telemetry (id INTEGER PRIMARY KEY AUTOINCREMENT, hive_id INTEGER NOT NULL, timestamp TEXT NOT NULL, epoch_sec INTEGER NOT NULL,
  brood_core_temp REAL NOT NULL, frame_t1 REAL NOT NULL, frame_t2 REAL NOT NULL, frame_t3 REAL NOT NULL, frame_t4 REAL NOT NULL, frame_t5 REAL NOT NULL,
  humidity REAL NOT NULL, voc_gas_res REAL NOT NULL, co2_ppm REAL NOT NULL, weight_kg REAL NOT NULL, lux REAL NOT NULL, tilt_deg REAL NOT NULL,
  fft_b1 REAL NOT NULL, fft_b2 REAL NOT NULL, fft_b3 REAL NOT NULL, fft_b4 REAL NOT NULL, fft_b5 REAL NOT NULL, fft_b6 REAL NOT NULL,
  fft_b7 REAL NOT NULL, fft_b8 REAL NOT NULL, ai_diagnosis TEXT NOT NULL, ai_confidence REAL NOT NULL, rssi_dbm INTEGER,
  FOREIGN KEY (hive_id) REFERENCES hives (hive_id));
CREATE INDEX idx_telemetry_hive_time ON telemetry (hive_id, epoch_sec DESC);
CREATE TABLE alerts (id INTEGER PRIMARY KEY AUTOINCREMENT, hive_id INTEGER NOT NULL, timestamp TEXT NOT NULL, epoch_sec INTEGER NOT NULL,
  alert_type TEXT NOT NULL, severity TEXT NOT NULL, message TEXT NOT NULL, confidence REAL NOT NULL, resolved INTEGER DEFAULT 0);
INSERT INTO telemetry VALUES (1, 3, 't', 1, 34.8, 33, 33, 33, 33, 33, 50, 100, 800, 30, 1000, 0, .1, .1, .1, .1, .1, .1, .1, .1, 'HEALTHY_NORMAL', 0.9, -77);
INSERT INTO alerts VALUES (1, 3, 't', 1, 'QUEENLESS_DISTRESS', 'WARNING', 'AI Diagnostic Alert', 0.95, 0);
PRAGMA user_version = 2;
"""


def test_old_database_keeps_its_readings_and_loses_the_invented_labels(tmp_path, monkeypatch):
    db = tmp_path / "old.db"
    with sqlite3.connect(db) as conn:
        conn.executescript(OLD_DATABASE)
    monkeypatch.setattr(server, "DB_PATH", db)
    for _ in range(2):  # a second start must change nothing
        server.init_database()
    with server.closing(server.get_db()) as conn:
        row = dict(conn.execute("SELECT * FROM telemetry").fetchone())
        assert (row["brood_core_temp"], row["nest_temp"], row["rssi_dbm"], row["fft_b8"]) == (34.8, 34.8, -77, 0.1)
        assert not {"ai_diagnosis", "ai_confidence"} & set(row)
        assert conn.execute("SELECT resolved FROM alerts").fetchone()[0] == 1
        assert conn.execute("PRAGMA user_version").fetchone()[0] == server.SCHEMA_VERSION
        assert not conn.execute("SELECT name FROM sqlite_master WHERE name LIKE '%legacy'").fetchall()
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()
    monkeypatch.setattr(server, "BEEVIL_API_KEY", "test-key")
    monkeypatch.setattr(server, "BEEVIL_DEMO_MODE", False)
    with TestClient(server.app, headers={"X-API-Key": "test-key"}) as client:
        assert post(client).status_code == 200  # a frame with missing sensors fits the new table


def test_empty_live_registry_and_absent_sensors(live_client):
    p = unpack_lora_payload(v2_frame(hive=91, brood=-9999))
    r = live_client.post("/api/v1/telemetry", json={**p, "rssi_dbm": -95})
    assert r.json()["alerts"] == [] and r.json()["nest_temp"] is None
    data = live_client.get("/api/v1/hives/91").json()
    assert data["hive"]["status"] == "NO_TEMPERATURE"
    assert data["recent_telemetry"][0]["rssi_dbm"] == -95
    assert not data["recent_alerts"]
    assert count("SELECT COUNT(*) FROM pragma_foreign_key_check") == 0


def test_failed_storage_does_not_consume_counter(live_client):
    with sqlite3.connect(server.DB_PATH) as c:
        c.execute("CREATE TRIGGER fail_write BEFORE INSERT ON telemetry BEGIN SELECT RAISE(ABORT,'write failure'); END")
    with pytest.raises(sqlite3.IntegrityError, match="write failure"):
        post(live_client, seq=37)
    assert count("SELECT COUNT(*) FROM link_stats") == 0
    assert count("SELECT COUNT(*) FROM hives") == 0
    with sqlite3.connect(server.DB_PATH) as c:
        c.execute("DROP TRIGGER fail_write")
    assert post(live_client, seq=37).json()["status"] == "SUCCESS"
