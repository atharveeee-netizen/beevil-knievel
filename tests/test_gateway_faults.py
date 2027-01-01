"""Regression tests for the gateway faults found in the December 2026 audit."""
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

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


def test_loud_engine_noise_cannot_hide_a_cold_or_cooling_nest(client):
    assert post(client, hive_id=901, brood_core_temp=19.0, fft_bands=DIESEL)["alerts"] == ["NEST_COLD"]
    assert post(client, hive_id=902, flags=0x80, fft_bands=DIESEL)["alerts"] == ["NEST_COOLING"]
    assert post(client, hive_id=903, fft_bands=DIESEL)["alerts"] == []


def test_a_hive_with_only_ds18b20_probes_is_watched(client):
    body = post(client, hive_id=907, brood_core_temp=None, frame_temps=[28.0, None, 30.2, None, None])
    assert body["nest_temp"] == 30.2 and body["alerts"] == ["NEST_COOL"]
    hive = client.get("/api/v1/hives/907").json()["hive"]
    assert (hive["nest_sensor"], hive["status"]) == ("DS18B20", "WARNING")


def open_alerts(client, hive):
    return [a["type"] for a in client.get(f"/api/v1/hives/{hive}").json()["hive"]["alerts"]]


def test_one_alert_per_event_which_closes_after_recovery(client):
    for t in (34.8, 31.0, 31.6, 31.2, 31.9):  # hovering at the limit
        post(client, hive_id=908, brood_core_temp=t)
    assert open_alerts(client, 908) == ["NEST_COOL"]
    post(client, hive_id=908, brood_core_temp=None, frame_temps=[None] * 5)
    assert open_alerts(client, 908) == ["NEST_COOL"], "a broken sensor is not a recovery"
    post(client, hive_id=908, brood_core_temp=33.0)
    assert open_alerts(client, 908) == []
    history = client.get("/api/v1/hives/908").json()["recent_alerts"]
    assert len(history) == 1 and history[0]["resolved_epoch"]


def test_silent_hive_is_not_shown_as_fine(client):
    import time
    with srv.closing(srv.get_db()) as conn, conn:
        conn.execute("INSERT INTO hives (hive_id, name, location, installation_date) VALUES (909, 'Hive 909', '', '')")
    assert client.get("/api/v1/hives/909").json()["hive"]["status"] == "SILENT"
    srv.store_reading(srv.TelemetryPayload(**reading(hive_id=909)), int(time.time()) - 3600)
    assert client.get("/api/v1/hives/909").json()["hive"]["status"] == "SILENT"
    post(client, hive_id=909)
    assert client.get("/api/v1/hives/909").json()["hive"]["status"] == "OK"


def test_demo_node_is_labelled_in_live_mode(client, monkeypatch):
    monkeypatch.setattr(srv, "BEEVIL_DEMO_MODE", False)
    monkeypatch.setattr(srv, "BEEVIL_API_KEY", "k")
    monkeypatch.setattr(srv, "BEEVIL_VIEW_PASSWORD", "p")
    client.post("/api/v1/login", json={"password": "p"})
    for hive, flags in ((910, 0x81), (911, 0x80)):
        assert client.post("/api/v1/telemetry", json=reading(hive_id=hive, flags=flags), headers={"X-API-Key": "k"}).status_code == 200
    demo, real = (client.get(f"/api/v1/hives/{h}").json()["hive"] for h in (910, 911))
    assert demo["demo"] and "(demonstration)" in demo["alerts"][0]["text"]
    assert not real["demo"] and "demonstration" not in real["alerts"][0]["text"]


def test_low_battery_raises_one_open_alert(client):
    for flags in (0x20, 0, 0x20, 0x20):
        post(client, hive_id=904, flags=flags)
    alerts = client.get("/api/v1/hives/904").json()["recent_alerts"]
    assert [a["alert_type"] for a in alerts].count("LOW_BATTERY") == 1


def test_temperature_series_has_a_limited_number_of_points(client):
    import time
    now = int(time.time())
    post(client, hive_id=912)
    with srv.closing(srv.get_db()) as conn, conn:
        conn.executemany("INSERT INTO telemetry (hive_id, timestamp, epoch_sec, nest_temp) VALUES (912, '', ?, ?)",
                         [(now - 80 * k, 34.0 + k % 2) for k in range(1, 1000)])
    data = client.get("/api/v1/hives/912/temperature?hours=24").json()
    assert 350 <= len(data["points"]) <= 405
    assert all(34 <= v <= 35 for _, v in data["points"])
    assert len(client.get("/api/v1/hives/912/temperature?hours=0.25").json()["points"]) in (11, 12)


# ---------------------------------------------------------------- who may see and send
@pytest.fixture
def live(client, monkeypatch):
    monkeypatch.setattr(srv, "BEEVIL_DEMO_MODE", False)
    monkeypatch.setattr(srv, "BEEVIL_API_KEY", "key")
    monkeypatch.setattr(srv, "BEEVIL_VIEW_PASSWORD", "honey")
    client.cookies.clear()
    srv._failed_logins.clear()
    yield client
    client.cookies.clear()
    srv._failed_logins.clear()


PAGES = ["/api/v1/hives", "/api/v1/hives/901", "/api/v1/hives/901/temperature", "/api/v1/hives/901/link", "/api/v1/alerts"]


def test_readings_need_a_login(live):
    assert [live.get(p).status_code for p in PAGES] == [401] * 5
    assert live.get("/api/v1/status").json()["may_view"] is False
    with pytest.raises(WebSocketDisconnect):
        with live.websocket_connect("/api/v1/ws/live"):
            pass
    reply = live.post("/api/v1/login", json={"password": "honey"})
    cookie = reply.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert live.get("/api/v1/hives").status_code == 200
    with live.websocket_connect("/api/v1/ws/live") as ws:
        live.post("/api/v1/telemetry", json=reading(hive_id=913), headers={"X-API-Key": "key"})
        assert ws.receive_json()["hive_id"] == 913
    live.post("/api/v1/logout")
    assert live.get("/api/v1/hives").status_code == 401


def test_login_cannot_be_guessed_quickly(live):
    assert [live.post("/api/v1/login", json={"password": str(i)}).status_code for i in range(7)] == [401] * 5 + [429] * 2
    assert live.post("/api/v1/login", json={"password": "honey"}).status_code == 429


def test_the_sender_key_does_not_open_the_dashboard(live):
    assert live.get("/api/v1/hives", headers={"X-API-Key": "key"}).status_code == 401


def test_live_mode_without_a_password_shows_nothing(live, monkeypatch):
    monkeypatch.setattr(srv, "BEEVIL_VIEW_PASSWORD", "")
    assert live.get("/api/v1/hives").status_code == 503
    assert live.post("/api/v1/login", json={"password": ""}).status_code == 401


def test_signed_frame_is_stored_once_and_forgeries_never(client):
    from gateway.frame_auth import node_key, sign
    from gateway.lora_receiver import read_radio_frame
    from tests.test_gateway_integrity import v2_frame
    master = bytes(range(32))
    first = sign(v2_frame(hive=914, seq=7), 41, node_key(master, 914))
    data = read_radio_frame(first, master)
    assert client.post("/api/v1/telemetry", json=data).json()["status"] == "SUCCESS"
    assert client.post("/api/v1/telemetry", json=data).json()["seq_state"] == "REPLAY"
    after_reboot = sign(v2_frame(hive=914, seq=1), (1 << 32) + 1, node_key(master, 914))
    assert client.post("/api/v1/telemetry", json=read_radio_frame(after_reboot, master)).json()["seq_state"] == "RESET"
    assert read_radio_frame(sign(v2_frame(hive=914), 99, node_key(master, 915)), master) is None  # key of another node
    assert read_radio_frame(v2_frame(hive=914), master) is None                                   # unsigned
    assert read_radio_frame(first, None) is None                                                  # cannot be checked
    assert read_radio_frame(v2_frame(hive=914), None)["hive_id"] == 914


def test_usb_line_from_a_node_becomes_a_reading():
    import json
    from gateway.usb_node import reading_from_line
    from tests.test_gateway_integrity import v2_frame
    line = json.dumps({"packet": 1, "source": "REAL_SILICON", "frame": v2_frame(hive=3, brood=3471).hex().upper()})
    assert reading_from_line(line)["brood_core_temp"] == 34.71
    for bad in ("", "[BOOT COMPLETE]", "{}", '{"frame":"zz"}', '{"frame":"00"}', "[1]", line[:-9]):
        assert reading_from_line(bad) is None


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
