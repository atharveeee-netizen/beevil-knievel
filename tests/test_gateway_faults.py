"""Regression tests for the gateway faults found in the December 2026 audit."""
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import gateway.server as srv

ROOT = Path(__file__).resolve().parents[1]
DIESEL = [0.9, 0.05, 0.05, 0.05, 0.05, 0.05, 0.0, 0.0]


def reading(**kw):
    base = dict(hive_id=900, brood_core_temp=34.8, frame_temps=[34.0] * 5, humidity=55, voc_gas_res=100, co2_ppm=900,
                weight_kg=30, lux=10, tilt_deg=1, flags=0, seq=None, version=2, fft_bands=[0.1, 0.3, 0.7, 0.2, 0.1, 0.1, 0, 0])
    return {**base, **kw}


@pytest.fixture(scope="module")
def client():
    with TestClient(srv.app) as c:
        yield c


def post(client, **kw):
    r = client.post("/api/v1/telemetry", json=reading(**kw))
    assert r.status_code == 200, r.text
    return r.json()


def test_diesel_noise_cannot_hide_a_cold_brood(client):
    assert post(client, hive_id=901, brood_core_temp=20.0, fft_bands=DIESEL)["diagnosis"] == "THERMAL_STRESS"


def test_diesel_noise_cannot_hide_the_queen_loss_flag(client):
    assert post(client, hive_id=902, flags=0x80, fft_bands=DIESEL)["diagnosis"] == "QUEENLESS_DISTRESS"


def test_diesel_noise_still_silences_a_sound_only_alarm(client):
    assert post(client, hive_id=903, fft_bands=DIESEL)["diagnosis"] == "HEALTHY_NORMAL"


def test_low_battery_raises_one_open_alert(client):
    for _ in range(3):
        post(client, hive_id=904, flags=0x20)
    alerts = client.get("/api/v1/hives/904").json()["recent_alerts"]
    assert [a["alert_type"] for a in alerts].count("LOW_BATTERY") == 1


def test_no_invented_mite_or_honey_forecast(client):
    post(client, hive_id=905, co2_ppm=2000)
    body = client.get("/api/v1/hives/905").json()
    assert set(body) == {"hive", "recent_telemetry", "recent_alerts"}


def test_live_mode_needs_the_key(client, monkeypatch):
    monkeypatch.setattr(srv, "BEEVIL_DEMO_MODE", False)
    monkeypatch.setattr(srv, "BEEVIL_API_KEY", "")
    assert client.post("/api/v1/telemetry", json=reading()).status_code == 503
    monkeypatch.setattr(srv, "BEEVIL_API_KEY", "secret")
    assert client.post("/api/v1/telemetry", json=reading()).status_code == 401
    assert client.post("/api/v1/telemetry", json=reading(hive_id=906), headers={"X-API-Key": "secret"}).status_code == 200


def test_live_mode_is_the_default():
    code = "import os; os.environ.pop('BEEVIL_DEMO_MODE', None); import gateway.server as s; print(s.BEEVIL_DEMO_MODE)"
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    assert out.strip().endswith("False")


def test_receiver_requires_the_checksum_by_default():
    text = (ROOT / "gateway/lora_receiver.py").read_text(encoding="utf-8")
    assert 'BooleanOptionalAction, default=True' in text
