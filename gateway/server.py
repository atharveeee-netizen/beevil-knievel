"""Beevil Knievel gateway: stores hive readings, raises alerts and serves the dashboard.

Runs on a Raspberry Pi or a PC without the internet. Readings arrive by HTTP from
gateway.lora_receiver (radio) or gateway.usb_node (a node on a USB cable).

Alerts are fixed limits on measured values, or flags set by the node. Their names say what was
measured. None of them names a cause such as queen loss, swarming or mites, because nothing in
this project has shown that it can detect those. Sound is stored but never raises an alert.
"""
import asyncio
from contextlib import asynccontextmanager, closing
from datetime import datetime, timezone
import hmac
import json
import os
from pathlib import Path
import secrets
import sqlite3
import time
from typing import Annotated, Any, Dict, List, Optional

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
import uvicorn

from gateway.beevil_spec import ALERT_FLAG_BROOD_COOLING, ALERT_FLAG_LOW_BATTERY_SOC, ALERT_FLAG_TILT_TAMPER, STATUS_FLAG_DEMO
from gateway.frame_auth import accept_counter
from gateway.telegram_notifier import send_telegram_alert

BASE_DIR = Path(__file__).resolve().parent
STATIC = BASE_DIR / "static"
DB_PATH = Path(os.getenv("BEEVIL_DB_PATH", str(BASE_DIR / "beevil_telemetry.db")))
# Demo mode: works without a key or password, and the dashboard says that the data is simulated.
BEEVIL_DEMO_MODE = os.getenv("BEEVIL_DEMO_MODE", "false").lower() in ("true", "1", "yes")
BEEVIL_API_HOST = os.getenv("BEEVIL_API_HOST", "127.0.0.1")
BEEVIL_API_PORT = int(os.getenv("BEEVIL_API_PORT", "8000"))
BEEVIL_API_KEY = os.getenv("BEEVIL_API_KEY", "")              # needed to post readings
BEEVIL_VIEW_PASSWORD = os.getenv("BEEVIL_VIEW_PASSWORD", "")  # needed to see them

SILENT_AFTER_S = 30 * 60  # a field node reports every five minutes

# --------------------------------------------------------------------------- alerts
ALERTS = {
    "TILTED": ("CRITICAL", "Hive tilted by more than 15 degrees"),
    "NEST_COLD": ("CRITICAL", "Nest below 20 °C"),
    "NEST_COOLING": ("WARNING", "Nest is cooling"),
    "NEST_COOL": ("WARNING", "Nest below 31.5 °C"),
    "HIGH_CO2": ("WARNING", "CO2 above 2,800 ppm"),
    "LOW_BATTERY": ("WARNING", "Low battery"),
}


def check_reading(nest_c: Optional[float], tilt_deg: Optional[float], co2_ppm: Optional[float], flags: int):
    """(alerts this reading raises, alerts it can clear).

    A missing sensor clears nothing: a broken probe must not look like a recovery. Each limit has a
    margin before it clears, so a value that hovers at the limit does not raise alert after alert.
    """
    raised, cleared = set(), set()
    if flags & ALERT_FLAG_TILT_TAMPER or (tilt_deg is not None and tilt_deg > 15):
        raised.add("TILTED")
    elif tilt_deg is not None and tilt_deg < 12:
        cleared.add("TILTED")
    if co2_ppm is not None:
        if co2_ppm > 2800:
            raised.add("HIGH_CO2")
        elif co2_ppm < 2600:
            cleared.add("HIGH_CO2")
    cold = nest_c is not None and nest_c < 20
    cooling = bool(flags & ALERT_FLAG_BROOD_COOLING) and not cold
    cool = nest_c is not None and nest_c < 31.5 and not cold and not cooling
    raised |= {name for name, on in (("NEST_COLD", cold), ("NEST_COOLING", cooling), ("NEST_COOL", cool)) if on}
    if nest_c is not None:
        cleared |= {name for name, off in (("NEST_COLD", nest_c > 20.5), ("NEST_COOLING", not cooling),
                                           ("NEST_COOL", nest_c > 32 or cooling or cold)) if off}
    if flags & ALERT_FLAG_LOW_BATTERY_SOC:
        raised.add("LOW_BATTERY")
    return raised, cleared - raised


# --------------------------------------------------------------------------- database
SCHEMA_VERSION = 3

HIVES_DDL = """
CREATE TABLE IF NOT EXISTS hives (
    hive_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    location TEXT NOT NULL,
    installation_date TEXT NOT NULL,
    last_seen_epoch INTEGER DEFAULT 0
)"""

TELEMETRY_DDL = """
CREATE TABLE IF NOT EXISTS telemetry (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    hive_id INTEGER NOT NULL REFERENCES hives (hive_id),
    timestamp TEXT NOT NULL,
    epoch_sec INTEGER NOT NULL,
    nest_temp REAL,
    brood_core_temp REAL,
    frame_t1 REAL, frame_t2 REAL, frame_t3 REAL, frame_t4 REAL, frame_t5 REAL,
    humidity REAL, voc_gas_res REAL, co2_ppm REAL, weight_kg REAL, lux REAL, tilt_deg REAL,
    fft_b1 REAL, fft_b2 REAL, fft_b3 REAL, fft_b4 REAL, fft_b5 REAL, fft_b6 REAL, fft_b7 REAL, fft_b8 REAL,
    flags INTEGER NOT NULL DEFAULT 0,
    rssi_dbm INTEGER
)"""

ALERTS_DDL = """
CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    hive_id INTEGER NOT NULL REFERENCES hives (hive_id),
    timestamp TEXT NOT NULL,
    epoch_sec INTEGER NOT NULL,
    alert_type TEXT NOT NULL,
    severity TEXT NOT NULL,
    message TEXT NOT NULL,
    resolved INTEGER NOT NULL DEFAULT 0,
    resolved_epoch INTEGER
)"""

LINK_DDL = """
CREATE TABLE IF NOT EXISTS link_stats (
    hive_id INTEGER PRIMARY KEY,
    last_seq INTEGER NOT NULL,
    last_rx_epoch INTEGER NOT NULL,
    frames_accepted INTEGER NOT NULL DEFAULT 0,
    frames_duplicate INTEGER NOT NULL DEFAULT 0,
    frames_missed_est INTEGER NOT NULL DEFAULT 0,
    seq_resets INTEGER NOT NULL DEFAULT 0
)"""


def get_db():
    conn = sqlite3.connect(str(DB_PATH), timeout=15.0, check_same_thread=False)
    conn.execute("PRAGMA foreign_keys=ON")
    conn.row_factory = sqlite3.Row
    return conn


def _columns(conn, table):
    return [r["name"] for r in conn.execute(f"PRAGMA table_info({table})")]


def _migrate(conn):
    """Bring a database from an older gateway up to date. Every reading is kept.

    Older versions stored a diagnosis and a confidence for each reading. Both were invented by fixed
    rules, so they are dropped, and alerts raised by those rules are closed.
    """
    if conn.execute("PRAGMA user_version").fetchone()[0] >= SCHEMA_VERSION:
        return
    conn.execute("PRAGMA foreign_keys=OFF")  # has no effect inside a transaction
    try:
        conn.execute("BEGIN IMMEDIATE")
        for table, ddl in (("telemetry", TELEMETRY_DDL), ("alerts", ALERTS_DDL)):
            old = _columns(conn, table)
            if not old:
                continue
            conn.execute(f"ALTER TABLE {table} RENAME TO {table}_legacy")
            conn.execute(ddl)
            shared = ", ".join(c for c in _columns(conn, table) if c in old)
            conn.execute(f"INSERT INTO {table} ({shared}) SELECT {shared} FROM {table}_legacy")
            conn.execute(f"DROP TABLE {table}_legacy")
            conn.execute("UPDATE telemetry SET nest_temp = brood_core_temp" if table == "telemetry" else "UPDATE alerts SET resolved = 1")
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def init_database():
    with closing(get_db()) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute(HIVES_DDL)
        _migrate(conn)
        for ddl in (TELEMETRY_DDL, ALERTS_DDL, LINK_DDL,
                    "CREATE TABLE IF NOT EXISTS verified_counter(hive INTEGER PRIMARY KEY, value INTEGER NOT NULL)",
                    "CREATE INDEX IF NOT EXISTS idx_telemetry_hive_time ON telemetry (hive_id, epoch_sec DESC)",
                    "CREATE INDEX IF NOT EXISTS idx_alerts_hive_time ON alerts (hive_id, epoch_sec DESC)",
                    "CREATE INDEX IF NOT EXISTS idx_alerts_unresolved ON alerts (resolved, epoch_sec DESC)"):
            conn.execute(ddl)
        # Older versions could store readings for hives that were never registered.
        conn.execute("""INSERT OR IGNORE INTO hives (hive_id, name, location, installation_date)
                        SELECT DISTINCT hive_id, printf('Hive %d', hive_id), 'Unassigned', 'Unknown' FROM
                        (SELECT hive_id FROM telemetry UNION SELECT hive_id FROM alerts)""")
        conn.commit()


SEQ_MODULO = 1 << 16
SEQ_STALE_WINDOW = 8  # a frame this far behind the last accepted one is a duplicate or late arrival


def track_sequence(cursor, hive_id: int, seq: Optional[int], now_epoch: int) -> Dict[str, Any]:
    """Update link statistics from the 16-bit sequence counter of a v2 frame.

    Returns {"state", "missed"}. State is UNSEQUENCED, FIRST, OK, GAP, RESET, DUPLICATE or STALE.
    The last two mean that the frame must not be stored again. This finds repeats and gaps. It does
    not stop a forged frame: that is what the signature (gateway/frame_auth.py) is for.
    """
    if seq is None:
        return {"state": "UNSEQUENCED", "missed": 0}
    row = cursor.execute("SELECT last_seq FROM link_stats WHERE hive_id = ?", (hive_id,)).fetchone()
    if row is None:
        cursor.execute("INSERT INTO link_stats (hive_id, last_seq, last_rx_epoch, frames_accepted) VALUES (?, ?, ?, 1)",
                       (hive_id, seq, now_epoch))
        return {"state": "FIRST", "missed": 0}

    ahead = (seq - row["last_seq"]) % SEQ_MODULO
    behind = (row["last_seq"] - seq) % SEQ_MODULO
    missed = 0
    if ahead == 0:
        state = "DUPLICATE"
    elif seq <= 2 and ahead > SEQ_STALE_WINDOW:
        state = "RESET"  # counter restarted: the node rebooted
    elif ahead < SEQ_MODULO // 2:
        missed = ahead - 1
        state = "OK" if missed == 0 else "GAP"
    elif behind <= SEQ_STALE_WINDOW:
        state = "STALE"
    else:
        state = "RESET"

    if state in ("DUPLICATE", "STALE"):
        cursor.execute("UPDATE link_stats SET frames_duplicate = frames_duplicate + 1 WHERE hive_id = ?", (hive_id,))
    else:
        cursor.execute("""UPDATE link_stats SET last_seq = ?, last_rx_epoch = ?, frames_accepted = frames_accepted + 1,
                          frames_missed_est = frames_missed_est + ?, seq_resets = seq_resets + ? WHERE hive_id = ?""",
                       (seq, now_epoch, missed, state == "RESET", hive_id))
    return {"state": state, "missed": missed}


# --------------------------------------------------------------------------- readings
Celsius = Annotated[float, Field(ge=-55, le=125)]
Band = Annotated[float, Field(ge=0, le=1)]


class TelemetryPayload(BaseModel):
    hive_id: int = Field(..., ge=1, le=65535)
    brood_core_temp: Optional[Celsius] = Field(..., description="TMP117, °C")
    frame_temps: List[Optional[Celsius]] = Field(..., min_length=5, max_length=5, description="Up to five DS18B20 probes, °C")
    humidity: Optional[float] = Field(..., ge=0, le=100, description="SHTC3, % relative humidity")
    voc_gas_res: Optional[float] = Field(..., description="kOhm, no driver in the node yet")
    co2_ppm: Optional[float] = Field(..., ge=400, le=10000, description="ppm, no driver in the node yet")
    weight_kg: Optional[float] = Field(..., ge=0, le=200, description="kg, no driver in the node yet")
    lux: Optional[float] = Field(..., ge=0, description="lux, no driver in the node yet")
    tilt_deg: Optional[float] = Field(None, ge=0, le=90, description="degrees, no driver in the node yet")
    flags: int = Field(0, ge=0, le=255, description="Flags set by the node, see spec/beevil_spec.yaml")
    seq: Optional[int] = Field(None, ge=0, le=65535, description="Sequence counter, none for v1 frames")
    version: int = Field(2, ge=1, le=2)
    fft_bands: List[Band] = Field(..., min_length=8, max_length=8, description="Share of sound energy in eight bands")
    rssi_dbm: Optional[int] = Field(None, ge=-256, le=0)
    auth_counter: Optional[int] = Field(None, ge=1, lt=2**63, description="Counter of a signed frame whose tag the receiver has checked")
    timestamp: Optional[str] = None


def store_reading(p: TelemetryPayload, now_epoch: int) -> Dict[str, Any]:
    """Store one reading with its counters and alerts in one transaction."""
    now_iso = p.timestamp or datetime.fromtimestamp(now_epoch, timezone.utc).isoformat()
    probes = [t for t in p.frame_temps if t is not None]
    nest = p.brood_core_temp if p.brood_core_temp is not None else max(probes, default=None)
    new_alerts = []
    with closing(get_db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        cur = conn.cursor()
        if p.auth_counter is not None and not accept_counter(cur, p.hive_id, p.auth_counter):
            return {"status": "DUPLICATE", "hive_id": p.hive_id, "seq": p.seq, "seq_state": "REPLAY"}
        cur.execute("INSERT OR IGNORE INTO hives (hive_id, name, location, installation_date) VALUES (?, ?, 'Unassigned', ?)",
                    (p.hive_id, f"Hive {p.hive_id}", now_iso[:10]))
        link = track_sequence(cur, p.hive_id, p.seq if p.version == 2 else None, now_epoch)
        if link["state"] in ("DUPLICATE", "STALE"):
            return {"status": "DUPLICATE", "hive_id": p.hive_id, "seq": p.seq, "seq_state": link["state"]}

        row = dict(hive_id=p.hive_id, timestamp=now_iso, epoch_sec=now_epoch, nest_temp=nest, brood_core_temp=p.brood_core_temp,
                   humidity=p.humidity, voc_gas_res=p.voc_gas_res, co2_ppm=p.co2_ppm, weight_kg=p.weight_kg, lux=p.lux,
                   tilt_deg=p.tilt_deg, flags=p.flags, rssi_dbm=p.rssi_dbm,
                   **{f"frame_t{i + 1}": t for i, t in enumerate(p.frame_temps)},
                   **{f"fft_b{i + 1}": b for i, b in enumerate(p.fft_bands)})
        cur.execute(f"INSERT INTO telemetry ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))
        cur.execute("UPDATE hives SET last_seen_epoch = ? WHERE hive_id = ?", (now_epoch, p.hive_id))

        raised, cleared = check_reading(nest, p.tilt_deg, p.co2_ppm, p.flags)
        # The battery flag flickers near its limit, so it clears only after a day without it.
        if "LOW_BATTERY" not in raised and not cur.execute("SELECT 1 FROM telemetry WHERE hive_id = ? AND epoch_sec > ? AND flags & ? LIMIT 1",
                                                           (p.hive_id, now_epoch - 86400, ALERT_FLAG_LOW_BATTERY_SOC)).fetchone():
            cleared.add("LOW_BATTERY")
        open_now = {r["alert_type"] for r in cur.execute("SELECT alert_type FROM alerts WHERE hive_id = ? AND resolved = 0", (p.hive_id,))}
        for name in open_now & cleared:
            cur.execute("UPDATE alerts SET resolved = 1, resolved_epoch = ? WHERE hive_id = ? AND alert_type = ? AND resolved = 0", (now_epoch, p.hive_id, name))
        for name in sorted(raised - open_now):
            severity, text = ALERTS[name]
            text += " (demonstration)" if p.flags & STATUS_FLAG_DEMO else ""
            cur.execute("INSERT INTO alerts (hive_id, timestamp, epoch_sec, alert_type, severity, message) VALUES (?, ?, ?, ?, ?, ?)",
                        (p.hive_id, now_iso, now_epoch, name, severity, text))
            new_alerts.append((p.hive_id, name, severity, text))
    return {"status": "SUCCESS", "hive_id": p.hive_id, "nest_temp": nest, "alerts": sorted(raised | (open_now - cleared)),
            "new_alerts": new_alerts, "seq_state": link["state"], "frames_missed": link["missed"]}


# --------------------------------------------------------------------------- access
SESSION_COOKIE, SESSION_S = "beevil_session", 12 * 3600
_sessions: Dict[str, float] = {}   # token: expiry. Lost at a restart, which only means logging in again.
_failed_logins: List[float] = []


def _logged_in(cookies) -> bool:
    return _sessions.get(cookies.get(SESSION_COOKIE, ""), 0) > time.time()


def may_view(cookies) -> bool:
    return _logged_in(cookies) or (BEEVIL_DEMO_MODE and not BEEVIL_VIEW_PASSWORD)


def require_viewer(request: Request):
    if not BEEVIL_VIEW_PASSWORD and not BEEVIL_DEMO_MODE:
        raise HTTPException(503, "Set BEEVIL_VIEW_PASSWORD to see readings in live mode.")
    if not may_view(request.cookies):
        raise HTTPException(401, "Log in first.")


def require_sender_key(x_api_key: str = Header(default="")):
    """Only senders that hold the gateway key may post readings."""
    if not BEEVIL_API_KEY:
        if BEEVIL_DEMO_MODE:
            return
        raise HTTPException(503, "Set BEEVIL_API_KEY before accepting readings in live mode.")
    if not hmac.compare_digest(x_api_key.encode(), BEEVIL_API_KEY.encode()):
        raise HTTPException(401, "Missing or wrong X-API-Key header.")


# --------------------------------------------------------------------------- web
@asynccontextmanager
async def lifespan(app: FastAPI):
    init_database()
    yield


app = FastAPI(title="Beevil Knievel gateway", version="3.0.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")
_sockets: set = set()


async def broadcast(message: Dict[str, Any]):
    text = json.dumps(message)
    for socket in list(_sockets):
        try:
            await asyncio.wait_for(socket.send_text(text), 5)
        except Exception:
            _sockets.discard(socket)


@app.get("/", include_in_schema=False)
def dashboard():
    return FileResponse(STATIC / "index.html", headers={"Content-Security-Policy": "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'",
                                                        "Cache-Control": "no-cache"})


class Login(BaseModel):
    password: str = Field(..., max_length=200)


@app.post("/api/v1/login")
def login(body: Login, request: Request, response: Response):
    now = time.time()
    _failed_logins[:] = [t for t in _failed_logins if t > now - 60]
    if len(_failed_logins) >= 5:
        raise HTTPException(429, "Too many wrong passwords. Wait a minute.")
    if not BEEVIL_VIEW_PASSWORD or not hmac.compare_digest(body.password.encode(), BEEVIL_VIEW_PASSWORD.encode()):
        _failed_logins.append(now)
        raise HTTPException(401, "Wrong password.")
    for token in [t for t, end in _sessions.items() if end < now]:
        del _sessions[token]
    token = secrets.token_urlsafe(32)
    _sessions[token] = now + SESSION_S
    response.set_cookie(SESSION_COOKIE, token, max_age=SESSION_S, httponly=True, samesite="strict", secure=request.url.scheme == "https")
    return {"status": "OK"}


@app.post("/api/v1/logout")
def logout(request: Request, response: Response):
    _sessions.pop(request.cookies.get(SESSION_COOKIE, ""), None)
    response.delete_cookie(SESSION_COOKIE)
    return {"status": "OK"}


@app.get("/api/v1/status")
def status(request: Request):
    """Open to everyone: says only how the gateway is set up."""
    return {"mode": "DEMO" if BEEVIL_DEMO_MODE else "LIVE", "password_set": bool(BEEVIL_VIEW_PASSWORD),
            "logged_in": _logged_in(request.cookies), "may_view": may_view(request.cookies), "time": int(time.time())}


def _hives(conn, hive_id: Optional[int] = None) -> List[Dict[str, Any]]:
    now = int(time.time())
    where, args = ("WHERE h.hive_id = ?", (hive_id,)) if hive_id else ("", ())
    alerts: Dict[int, list] = {}
    for a in conn.execute("SELECT hive_id, alert_type, severity, message, epoch_sec FROM alerts WHERE resolved = 0 ORDER BY epoch_sec DESC"):
        alerts.setdefault(a["hive_id"], []).append({"type": a["alert_type"], "severity": a["severity"], "text": a["message"], "since": a["epoch_sec"]})
    hives = []
    for r in conn.execute(f"""
            SELECT h.hive_id, h.name, h.last_seen_epoch, t.nest_temp, t.brood_core_temp, t.humidity, t.rssi_dbm, t.flags
            FROM hives h LEFT JOIN telemetry t ON t.id =
              (SELECT id FROM telemetry WHERE hive_id = h.hive_id ORDER BY epoch_sec DESC, id DESC LIMIT 1)
            {where} ORDER BY h.hive_id""", args):
        mine = alerts.get(r["hive_id"], [])
        severities = {a["severity"] for a in mine}
        silent = now - (r["last_seen_epoch"] or 0) > SILENT_AFTER_S
        state = ("CRITICAL" if "CRITICAL" in severities else "WARNING" if severities else
                 "SILENT" if silent else "NO_TEMPERATURE" if r["nest_temp"] is None else "OK")
        hives.append({"hive_id": r["hive_id"], "name": r["name"], "status": state, "silent": silent,
                      "last_seen_epoch": r["last_seen_epoch"] or None, "nest_temp": r["nest_temp"],
                      "nest_sensor": None if r["nest_temp"] is None else "TMP117" if r["brood_core_temp"] is not None else "DS18B20",
                      "humidity": r["humidity"], "rssi_dbm": r["rssi_dbm"],
                      "demo": BEEVIL_DEMO_MODE or bool((r["flags"] or 0) & STATUS_FLAG_DEMO), "alerts": mine})
    return hives


@app.get("/api/v1/hives", dependencies=[Depends(require_viewer)])
def get_hives():
    """Every hive with its latest reading and open alerts."""
    with closing(get_db()) as conn:
        hives = _hives(conn)
    return {"count": len(hives), "hives": hives}


def _one_hive(conn, hive_id):
    found = _hives(conn, hive_id)
    if not found:
        raise HTTPException(404, f"Hive {hive_id} not found.")
    return found[0]


@app.get("/api/v1/hives/{hive_id}", dependencies=[Depends(require_viewer)])
def get_hive(hive_id: int):
    """One hive with its last 100 readings and last 20 alerts."""
    with closing(get_db()) as conn:
        return {"hive": _one_hive(conn, hive_id),
                "recent_telemetry": [dict(r) for r in conn.execute("SELECT * FROM telemetry WHERE hive_id = ? ORDER BY epoch_sec DESC, id DESC LIMIT 100", (hive_id,))],
                "recent_alerts": [dict(r) for r in conn.execute("SELECT * FROM alerts WHERE hive_id = ? ORDER BY epoch_sec DESC, id DESC LIMIT 20", (hive_id,))]}


@app.get("/api/v1/hives/{hive_id}/temperature", dependencies=[Depends(require_viewer)])
def get_temperature(hive_id: int, hours: float = Query(24, gt=0, le=24 * 31)):
    """Nest temperature for a chart, averaged so that there are at most about 400 points."""
    end = int(time.time())
    step = max(1, int(hours * 3600 / 400))
    with closing(get_db()) as conn:
        _one_hive(conn, hive_id)
        rows = conn.execute("""SELECT CAST(AVG(epoch_sec) AS INTEGER), AVG(nest_temp) FROM telemetry
                               WHERE hive_id = ? AND epoch_sec >= ? AND nest_temp IS NOT NULL GROUP BY epoch_sec / ? ORDER BY 1""",
                            (hive_id, end - int(hours * 3600), step)).fetchall()
    return {"start": end - int(hours * 3600), "end": end, "points": [[r[0], round(r[1], 2)] for r in rows]}


@app.get("/api/v1/hives/{hive_id}/link", dependencies=[Depends(require_viewer)])
def get_link(hive_id: int):
    """How many frames arrived, from the sequence counter."""
    with closing(get_db()) as conn:
        row = conn.execute("SELECT * FROM link_stats WHERE hive_id = ?", (hive_id,)).fetchone()
    if not row:
        raise HTTPException(404, f"No numbered frames received from hive {hive_id}.")
    stats = dict(row)
    stats["delivery_ratio_est"] = round(stats["frames_accepted"] / (stats["frames_accepted"] + stats["frames_missed_est"]), 4)
    return stats


@app.get("/api/v1/alerts", dependencies=[Depends(require_viewer)])
def get_alerts(unresolved_only: bool = True):
    with closing(get_db()) as conn:
        rows = [dict(r) for r in conn.execute(f"SELECT * FROM alerts {'WHERE resolved = 0' if unresolved_only else ''} ORDER BY epoch_sec DESC, id DESC LIMIT 50")]
    return {"count": len(rows), "alerts": rows}


@app.post("/api/v1/telemetry", dependencies=[Depends(require_sender_key)])
def ingest_telemetry(payload: TelemetryPayload, background_tasks: BackgroundTasks):
    result = store_reading(payload, int(time.time()))
    new_alerts = result.pop("new_alerts", [])
    if not BEEVIL_DEMO_MODE:  # simulated alerts never reach a phone
        # Messages go out after the transaction, so a slow network never holds up a reading.
        for alert in new_alerts:
            background_tasks.add_task(send_telegram_alert, *alert)
    if result["status"] == "SUCCESS":
        background_tasks.add_task(broadcast, {"event": "TELEMETRY_UPDATE", "hive_id": payload.hive_id, "alerts": result["alerts"]})
    return result


@app.websocket("/api/v1/ws/live")
async def live(socket: WebSocket):
    """Tells the dashboard that a hive has a new reading. The page then asks for it."""
    if not may_view(socket.cookies):
        await socket.close(code=1008)
        return
    await socket.accept()
    _sockets.add(socket)
    try:
        while True:
            await socket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        _sockets.discard(socket)


if __name__ == "__main__":
    missing = [] if BEEVIL_DEMO_MODE else [n for n, v in (("BEEVIL_API_KEY", BEEVIL_API_KEY), ("BEEVIL_VIEW_PASSWORD", BEEVIL_VIEW_PASSWORD)) if not v]
    if missing:
        raise SystemExit(f"Set {' and '.join(missing)} first, or try simulated data with: python -m gateway.demo")
    uvicorn.run(app, host=BEEVIL_API_HOST, port=BEEVIL_API_PORT)
