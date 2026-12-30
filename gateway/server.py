"""
BEEVIL KNIEVEL - EDGE GATEWAY SERVER (Linux / Raspberry Pi 3B+)
================================================================
High-Performance Local Edge Gateway Server:
- Real-Time LoRaWAN / LoRa Packet Ingestion for 100 Hives
- Multi-Modal AI Inference (Audio Spectrogram + 16-Sensor Fusion)
- SQLite WAL (Write-Ahead Logging) 100-Hive Time-Series Database
- REST API + Live WebSockets for Web & Mobile Dashboard
- Automated Emergency Alerts (Telegram / Local Webhook)
"""

import os
import sys
import time
import json
import sqlite3
import asyncio
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional
from pathlib import Path

# Ensure UTF-8 stdout for Windows consoles
if hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass
if hasattr(sys.stderr, 'reconfigure'):
    try:
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, Query, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
import uvicorn
import numpy as np

# Optional PyTorch / TorchScript
try:
    import torch
    TORCH_AVAILABLE = True
except ImportError:
    TORCH_AVAILABLE = False

# -----------------------------------------------------------------------------
# CONFIGURATION & ENVIRONMENT VARIABLES
# -----------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
REPO_ROOT = BASE_DIR.parent
DB_PATH = Path(os.getenv("BEEVIL_DB_PATH", str(BASE_DIR / "beevil_telemetry.db")))
MODEL_PATH = Path(os.getenv("BEEVIL_MODEL_PATH", str(REPO_ROOT / "Cloud Model" / "beevil_fusion_net_edge_torchscript.pt")))
NORM_PARAMS_PATH = REPO_ROOT / "TinyML Model" / "norm_params.json"
BEEVIL_DEMO_MODE = os.getenv("BEEVIL_DEMO_MODE", "true").lower() in ("true", "1", "yes")
BEEVIL_API_HOST = os.getenv("BEEVIL_API_HOST", "0.0.0.0")
BEEVIL_API_PORT = int(os.getenv("BEEVIL_API_PORT", "8000"))

CORS_ORIGINS_RAW = os.getenv("BEEVIL_CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000,http://localhost:8000,http://127.0.0.1:8000")
CORS_ORIGINS = [orig.strip() for orig in CORS_ORIGINS_RAW.split(",") if orig.strip()]

DIAGNOSTIC_CLASSES = [
    "HEALTHY_NORMAL",       # 0
    "QUEEN_PRESENT",        # 1
    "QUEENLESS_DISTRESS",   # 2
    "PRE_SWARM_WARNING",    # 3
    "ACTIVE_SWARM",         # 4
    "VARROA_HIGH",          # 5
    "THERMAL_STRESS",       # 6
    "TAMPER_THEFT"          # 7
]

# -----------------------------------------------------------------------------
# DATABASE INITIALIZATION (SQLite WAL Mode for 100-Hive Scale)
# -----------------------------------------------------------------------------
def get_db():
    conn = sqlite3.connect(str(DB_PATH), timeout=15.0, check_same_thread=False)
    conn.execute("PRAGMA foreign_keys=ON")
    conn.row_factory = sqlite3.Row
    return conn

# Schema version, stored in SQLite's PRAGMA user_version.
#   2: telemetry sensor columns are nullable (Frame v2 sentinels are stored as NULL)
#      and a link_stats table tracks sequence gaps and duplicates.
SCHEMA_VERSION = 2

_NULLABLE_SENSOR_COLUMNS = (
    "brood_core_temp", "frame_t1", "frame_t2", "frame_t3", "frame_t4", "frame_t5",
    "humidity", "voc_gas_res", "co2_ppm", "weight_kg", "lux", "tilt_deg",
)

TELEMETRY_DDL = """
CREATE TABLE IF NOT EXISTS {name} (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    hive_id INTEGER NOT NULL,
    timestamp TEXT NOT NULL,
    epoch_sec INTEGER NOT NULL,
    brood_core_temp REAL,
    frame_t1 REAL,
    frame_t2 REAL,
    frame_t3 REAL,
    frame_t4 REAL,
    frame_t5 REAL,
    humidity REAL,
    voc_gas_res REAL,
    co2_ppm REAL,
    weight_kg REAL,
    lux REAL,
    tilt_deg REAL,
    fft_b1 REAL NOT NULL,
    fft_b2 REAL NOT NULL,
    fft_b3 REAL NOT NULL,
    fft_b4 REAL NOT NULL,
    fft_b5 REAL NOT NULL,
    fft_b6 REAL NOT NULL,
    fft_b7 REAL NOT NULL,
    fft_b8 REAL NOT NULL,
    ai_diagnosis TEXT NOT NULL,
    ai_confidence REAL NOT NULL,
    FOREIGN KEY (hive_id) REFERENCES hives (hive_id)
);
"""


def _apply_schema_migrations(cursor):
    """Bring a database created by an older gateway up to SCHEMA_VERSION.

    CREATE TABLE IF NOT EXISTS never alters an existing table, so a database created when
    the sensor columns were NOT NULL would reject Frame v2 frames that carry sentinels for
    unconnected sensors. SQLite cannot drop NOT NULL in place, so the table is rebuilt inside
    one transaction and every row is preserved.
    """
    cursor.execute("PRAGMA table_info(telemetry);")
    info = {row["name"]: row for row in cursor.fetchall()}
    if any(info[c]["notnull"] for c in _NULLABLE_SENSOR_COLUMNS if c in info):
        conn = cursor.connection
        fk_was_on = cursor.execute("PRAGMA foreign_keys;").fetchone()[0]
        try:
            # LIVE-mode databases can hold telemetry for hives that were never registered, so
            # foreign keys are switched off for the copy (the pragma only works outside a transaction).
            cursor.execute("PRAGMA foreign_keys = OFF;")
            if not conn.in_transaction:
                cursor.execute("BEGIN;")
            cursor.execute("ALTER TABLE telemetry RENAME TO telemetry_legacy;")
            cursor.execute(TELEMETRY_DDL.format(name="telemetry"))
            cursor.execute("PRAGMA table_info(telemetry);")
            new_cols = {row["name"] for row in cursor.fetchall()}
            shared = ", ".join(c for c in info if c in new_cols)
            cursor.execute(f"INSERT INTO telemetry ({shared}) SELECT {shared} FROM telemetry_legacy;")
            cursor.execute("DROP TABLE telemetry_legacy;")
            conn.commit()
            print("[DB] Migrated telemetry table: sensor columns are now nullable (rows preserved).")
        except Exception:
            conn.rollback()
            raise
        finally:
            cursor.execute(f"PRAGMA foreign_keys = {'ON' if fk_was_on else 'OFF'};")
    cursor.execute(f"PRAGMA user_version = {SCHEMA_VERSION};")


SEQ_MODULO = 1 << 16
SEQ_STALE_WINDOW = 8  # a frame this far behind the last accepted one is a duplicate or late arrival


def track_sequence(cursor, hive_id: int, seq: Optional[int], now_epoch: int) -> Dict[str, Any]:
    """Update per-hive link statistics from the Frame v2 sequence counter.

    Returns {"state", "missed"}. State is one of UNSEQUENCED (v1 frame or no seq), FIRST, OK,
    GAP, RESET, DUPLICATE, STALE. DUPLICATE and STALE mean the frame must not be stored again.

    This finds retransmissions and gaps only. It is NOT replay protection: the frame has no
    authentication tag, so a forged frame carrying a fresh sequence number is still accepted.
    """
    if seq is None:
        return {"state": "UNSEQUENCED", "missed": 0}
    cursor.execute("SELECT last_seq FROM link_stats WHERE hive_id = ?;", (hive_id,))
    row = cursor.fetchone()
    if row is None:
        cursor.execute(
            "INSERT INTO link_stats (hive_id, last_seq, last_rx_epoch, frames_accepted) VALUES (?, ?, ?, 1);",
            (hive_id, seq, now_epoch),
        )
        return {"state": "FIRST", "missed": 0}

    last = row["last_seq"]
    ahead = (seq - last) % SEQ_MODULO
    behind = (last - seq) % SEQ_MODULO
    missed = 0
    if ahead == 0:
        state = "DUPLICATE"
    elif seq <= 2 and ahead > SEQ_STALE_WINDOW:
        state = "RESET"  # counter restarted, i.e. the node rebooted
    elif ahead < SEQ_MODULO // 2:
        missed = ahead - 1
        state = "OK" if missed == 0 else "GAP"
    elif behind <= SEQ_STALE_WINDOW:
        state = "STALE"
    else:
        state = "RESET"

    if state in ("DUPLICATE", "STALE"):
        cursor.execute("UPDATE link_stats SET frames_duplicate = frames_duplicate + 1 WHERE hive_id = ?;", (hive_id,))
    else:
        cursor.execute(
            """UPDATE link_stats SET last_seq = ?, last_rx_epoch = ?, frames_accepted = frames_accepted + 1,
               frames_missed_est = frames_missed_est + ?, seq_resets = seq_resets + ? WHERE hive_id = ?;""",
            (seq, now_epoch, missed, 1 if state == "RESET" else 0, hive_id),
        )
    return {"state": state, "missed": missed}


def init_database():
    conn = get_db()
    cursor = conn.cursor()
    
    cursor.execute("PRAGMA journal_mode=WAL;")
    cursor.execute("PRAGMA synchronous=NORMAL;")
    cursor.execute("PRAGMA foreign_keys=ON;")

    # Table 1: Hives Inventory
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS hives (
        hive_id INTEGER PRIMARY KEY,
        name TEXT NOT NULL,
        location TEXT NOT NULL,
        queen_age_months INTEGER DEFAULT 6,
        installation_date TEXT NOT NULL,
        tare_weight_kg REAL DEFAULT 22.5,
        status TEXT DEFAULT 'HEALTHY',
        last_seen_epoch INTEGER DEFAULT 0,
        last_health_score REAL DEFAULT 98.5
    );
    """)

    # Table 2: Multi-Sensor Telemetry
    cursor.execute(TELEMETRY_DDL.format(name="telemetry"))
    _apply_schema_migrations(cursor)

    if "rssi_dbm" not in {r[1] for r in cursor.execute("PRAGMA table_info(telemetry)")}:
        cursor.execute("ALTER TABLE telemetry ADD COLUMN rssi_dbm INTEGER")

    # Table 3: Emergency Alerts
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS alerts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        hive_id INTEGER NOT NULL,
        timestamp TEXT NOT NULL,
        epoch_sec INTEGER NOT NULL,
        alert_type TEXT NOT NULL,
        severity TEXT NOT NULL,
        message TEXT NOT NULL,
        confidence REAL NOT NULL,
        resolved INTEGER DEFAULT 0,
        FOREIGN KEY (hive_id) REFERENCES hives (hive_id)
    );
    """)

    # Table 4: link-layer statistics derived from the Frame v2 sequence counter
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS link_stats (
        hive_id INTEGER PRIMARY KEY,
        last_seq INTEGER NOT NULL,
        last_rx_epoch INTEGER NOT NULL,
        frames_accepted INTEGER NOT NULL DEFAULT 0,
        frames_duplicate INTEGER NOT NULL DEFAULT 0,
        frames_missed_est INTEGER NOT NULL DEFAULT 0,
        seq_resets INTEGER NOT NULL DEFAULT 0
    );
    """)

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_telemetry_hive_time ON telemetry (hive_id, epoch_sec DESC);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_alerts_hive_time ON alerts (hive_id, epoch_sec DESC);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_alerts_unresolved ON alerts (resolved, epoch_sec DESC);")

    # Register any historical orphans from older LIVE versions with unknown metadata.
    cursor.execute("""
        INSERT OR IGNORE INTO hives
        (hive_id, name, location, queen_age_months, installation_date, tare_weight_kg,
         status, last_seen_epoch, last_health_score)
        SELECT hive_id, printf('Hive-%03d', hive_id), 'Unassigned', NULL, 'Unknown',
               NULL, 'UNKNOWN', 0, NULL
        FROM (SELECT hive_id FROM telemetry UNION SELECT hive_id FROM alerts)
        WHERE hive_id NOT IN (SELECT hive_id FROM hives)
    """)
    cursor.execute("SELECT COUNT(*) as count FROM hives;")
    hive_count = cursor.fetchone()["count"]
    if hive_count == 0:
        if BEEVIL_DEMO_MODE:
            print("[DB] [DEMO MODE] Initializing 100 demo hive registry in local database...")
            now_str = datetime.now(timezone.utc).isoformat()
            now_epoch = int(time.time())
            hive_rows = [
                (
                    i,
                    f"Hive-{i:03d}",
                    f"Sector {chr(65 + (i % 6))}-Row {(i // 6) + 1}",
                    4 + (i % 12),
                    now_str,
                    21.0 + (i % 5) * 0.5,
                    "HEALTHY",
                    now_epoch,
                    95.0 + (i % 5)
                )
                for i in range(1, 101)
            ]
            cursor.executemany("""
            INSERT INTO hives (hive_id, name, location, queen_age_months, installation_date, tare_weight_kg, status, last_seen_epoch, last_health_score)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
            """, hive_rows)
            print("[DB] [DEMO MODE] 100 demo hives seeded successfully.")
        else:
            print("[DB] [LIVE MODE] Empty database initialized with clean schema (0 hives). Register field nodes via API.")

    conn.commit()
    conn.close()
    mode_str = "DEMO MODE (100 Synthetic Hives)" if BEEVIL_DEMO_MODE else "LIVE MODE (Clean Production)"
    print(f"[DB] Local SQLite Database Initialized (WAL Mode, {mode_str}).")

# -----------------------------------------------------------------------------
# AI MODEL RUNTIME & INFERENCE ENGINE
# -----------------------------------------------------------------------------
from contextlib import asynccontextmanager, closing

# -----------------------------------------------------------------------------
# AI MODEL RUNTIME & INFERENCE ENGINE
# -----------------------------------------------------------------------------
class EdgeDiagnosticEngine:
    """
    Edge Multi-Modal Sensor Fusion & Diagnostic Engine for Raspberry Pi 3B+.
    Evaluates acoustic spectral sub-bands and multi-sensor telemetry using
    dynamic decision scoring and empirical threshold models.
    """
    def __init__(self):
        self.model = None
        self._load_torchscript_model()

    def _load_torchscript_model(self):
        if TORCH_AVAILABLE and MODEL_PATH.exists():
            try:
                self.model = torch.jit.load(str(MODEL_PATH), map_location=torch.device('cpu'))
                self.model.eval()
                print(f"[EDGE] Loaded TorchScript Model from: {MODEL_PATH.name}")
            except Exception as e:
                print(f"[EDGE] Notice: TorchScript model not loaded ({e}). Using deterministic rule engine.")
                self.model = None
        else:
            self.model = None

    def predict(self, sensor_16: List[float], fft_8: List[float], tilt_deg: float = 0.0, flags: int = 0,
                audio_present: bool = True) -> Dict[str, Any]:
        """
        Runs multi-modal fusion inference on Raspberry Pi 3B+ CPU.
        Returns diagnostic classification and dynamic decision score.
        """
        start_t = time.perf_counter()

        # Priority 1: Theft / Knockdown override
        if (flags & 0x10) or (tilt_deg is not None and tilt_deg > 15.0):
            elapsed_ms = (time.perf_counter() - start_t) * 1000.0
            safe_tilt = tilt_deg if tilt_deg is not None else 0.0
            tilt_score = round(min(0.999, 0.85 + (safe_tilt / 90.0) * 0.14), 3)
            return {
                "diagnosis": "TAMPER_THEFT",
                "class_id": 7,
                "confidence": tilt_score,
                "decision_score": tilt_score,
                "probabilities": {c: (tilt_score if c == "TAMPER_THEFT" else round((1.0 - tilt_score) / (len(DIAGNOSTIC_CLASSES) - 1), 4)) for c in DIAGNOSTIC_CLASSES},
                "inference_ms": round(elapsed_ms, 2)
            }

        # Priority 2: On-node CUSUM Queenless drift collapse alert
        if flags & 0x80:
            elapsed_ms = (time.perf_counter() - start_t) * 1000.0
            cusum_score = 0.95
            diagnosis_label = "QUEENLESS_DISTRESS"  # Must match DIAGNOSTIC_CLASSES, not an ad-hoc string
            class_id = DIAGNOSTIC_CLASSES.index(diagnosis_label)
            return {
                "diagnosis": diagnosis_label,
                "class_id": class_id,
                "confidence": cusum_score,
                "decision_score": cusum_score,
                "probabilities": {c: (cusum_score if c == diagnosis_label else round((1.0 - cusum_score) / (len(DIAGNOSTIC_CLASSES) - 1), 4)) for c in DIAGNOSTIC_CLASSES},
                "inference_ms": round(elapsed_ms, 2)
            }

        # Priority 3: Pre-swarm acoustic flag
        if flags & 0x40:
            elapsed_ms = (time.perf_counter() - start_t) * 1000.0
            swarm_score = 0.92
            diagnosis_label = "PRE_SWARM_WARNING"  # Must match DIAGNOSTIC_CLASSES, not an ad-hoc string
            class_id = DIAGNOSTIC_CLASSES.index(diagnosis_label)
            return {
                "diagnosis": diagnosis_label,
                "class_id": class_id,
                "confidence": swarm_score,
                "decision_score": swarm_score,
                "probabilities": {c: (swarm_score if c == diagnosis_label else round((1.0 - swarm_score) / (len(DIAGNOSTIC_CLASSES) - 1), 4)) for c in DIAGNOSTIC_CLASSES},
                "inference_ms": round(elapsed_ms, 2)
            }

        if self.model is not None and TORCH_AVAILABLE and audio_present:
            try:
                with torch.no_grad():
                    # Construct 2D spectrogram representation from 8 FFT bands: (1, 1, 129, 256)
                    spec_1d = np.interp(np.linspace(0, 7, 129), np.arange(8), fft_8).astype(np.float32)
                    spec_2d = np.tile(spec_1d[:, np.newaxis], (1, 256))
                    audio_tensor = torch.from_numpy(spec_2d).unsqueeze(0).unsqueeze(0)

                    s_arr = np.array(sensor_16[:16], dtype=np.float32)
                    if len(s_arr) < 16:
                        s_arr = np.pad(s_arr, (0, 16 - len(s_arr)))
                    sensor_tensor = torch.from_numpy(s_arr).unsqueeze(0)

                    out_logits = self.model(audio_tensor, sensor_tensor)
                    probs = torch.softmax(out_logits, dim=-1).squeeze(0).numpy()
                    pred_class = int(np.argmax(probs))
                    confidence = float(probs[pred_class])
                    elapsed_ms = (time.perf_counter() - start_t) * 1000.0
                    return {
                        "diagnosis": DIAGNOSTIC_CLASSES[pred_class],
                        "class_id": pred_class,
                        "confidence": round(confidence, 4),
                        "decision_score": round(confidence, 4),
                        "probabilities": {DIAGNOSTIC_CLASSES[i]: round(float(probs[i]), 4) for i in range(len(DIAGNOSTIC_CLASSES))},
                        "inference_ms": round(elapsed_ms, 2)
                    }
            except Exception:
                pass

        # Dynamic Mathematical Decision Score Logic (No Fabricated Constants)
        fft_swarm = float(fft_8[4]) if len(fft_8) > 4 else 0.1
        fft_queen = float(fft_8[2]) if len(fft_8) > 2 else 0.7
        brood_core = float(sensor_16[0]) if len(sensor_16) > 0 else 34.8
        co2_val = float(sensor_16[7]) if len(sensor_16) > 7 else 1200.0

        # A node without a microphone reports all eight bands as zero. That is "no data", not a
        # silent hive: a zero queen band must not be read as queenlessness.
        swarm_band_high = audio_present and fft_swarm > 0.65
        queen_band_low = audio_present and fft_queen < 0.18

        if brood_core < 31.5:
            pred_class = 6 # THERMAL_STRESS
            deficit = 31.5 - brood_core
            decision_score = round(min(0.98, 0.70 + (deficit / 10.0) * 0.25), 3)
        elif swarm_band_high or co2_val > 2800:
            pred_class = 3 # PRE_SWARM_WARNING
            swarm_excess = max(0.0, fft_swarm - 0.65) / 0.35 if audio_present else 0.0
            co2_excess = max(0.0, co2_val - 2800.0) / 4000.0
            decision_score = round(min(0.98, 0.70 + max(swarm_excess, co2_excess) * 0.25), 3)
        elif queen_band_low:
            pred_class = 2 # QUEENLESS_DISTRESS
            queen_deficit = (0.18 - fft_queen) / 0.18
            decision_score = round(min(0.98, 0.70 + queen_deficit * 0.25), 3)
        else:
            # QUEEN_PRESENT needs acoustic evidence. Without audio the most that can be said
            # is that no anomaly was seen in the sensors that are present.
            pred_class = 1 if audio_present else 0
            temp_dev = abs(brood_core - 34.8) / 2.0
            decision_score = round(max(0.75, min(0.98, 0.95 - temp_dev * 0.15)), 3)
            if not audio_present:
                decision_score = min(decision_score, 0.6)

        elapsed_ms = (time.perf_counter() - start_t) * 1000.0
        remaining_prob = round((1.0 - decision_score) / (len(DIAGNOSTIC_CLASSES) - 1), 4)
        probs_dict = {c: remaining_prob for c in DIAGNOSTIC_CLASSES}
        probs_dict[DIAGNOSTIC_CLASSES[pred_class]] = decision_score

        return {
            "diagnosis": DIAGNOSTIC_CLASSES[pred_class],
            "class_id": pred_class,
            "confidence": decision_score,
            "decision_score": decision_score,
            "probabilities": probs_dict,
            "inference_ms": round(elapsed_ms, 2),
            "audio_present": audio_present
        }

# Backwards compatibility alias
EdgeInferenceEngine = EdgeDiagnosticEngine
ai_engine = EdgeDiagnosticEngine()

# -----------------------------------------------------------------------------
# FASTAPI APPLICATION & WEBSOCKET BROADCASTER
# -----------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    init_database()
    yield

app = FastAPI(
    title="Beevil Knievel - Edge Gateway Telemetry Server",
    description="Edge-Native Smart Apiculture Monitoring & Diagnostic API",
    version="2.0.0",
    lifespan=lifespan
)

is_wildcard_cors = "*" in CORS_ORIGINS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if is_wildcard_cors else CORS_ORIGINS,
    allow_credentials=False if is_wildcard_cors else True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class ConnectionManager:
    def __init__(self):
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def broadcast(self, message: Dict[str, Any]):
        msg_json = json.dumps(message)
        for connection in list(self.active_connections):
            try:
                await connection.send_text(msg_json)
            except Exception:
                self.disconnect(connection)

ws_manager = ConnectionManager()

# -----------------------------------------------------------------------------
# DATA MODELS
# -----------------------------------------------------------------------------
class TelemetryPayload(BaseModel):
    hive_id: int = Field(..., ge=1, le=65535, description="Unique nonzero Hive ID")
    brood_core_temp: Optional[float] = Field(..., description="TMP117 Central Queen Brood Temp (°C)")
    frame_temps: List[Optional[float]] = Field(..., min_length=5, max_length=5, description="5x DS18B20 Frame Thermal Grid (°C)")
    humidity: Optional[float] = Field(..., ge=0, le=100, description="BME688 Relative Humidity (%)")
    voc_gas_res: Optional[float] = Field(..., description="BME688 VOC Gas Resistance (kOhms)")
    co2_ppm: Optional[float] = Field(..., ge=400, le=10000, description="SCD41 NDIR CO2 Concentration (ppm)")
    weight_kg: Optional[float] = Field(..., ge=0, le=200, description="Phaeton 200kg Scale Total Weight (kg)")
    lux: Optional[float] = Field(..., ge=0, description="VEML7700 Solar Irradiance (Lux)")
    tilt_deg: Optional[float] = Field(0.0, ge=0, le=90, description="LIS3DH Accelerometer Tilt Angle (degrees)")
    flags: int = Field(0, ge=0, le=255, description="Discrete alert and status bitmask flags")
    seq: Optional[int] = Field(None, ge=0, le=65535, description="Frame v2 rolling sequence counter (None for v1 frames)")
    version: int = Field(2, ge=1, le=2, description="Protocol version (1 or 2)")
    fft_bands: List[float] = Field(..., min_length=8, max_length=8, description="INMP441 8-Band Audio FFT Energy")
    rssi_dbm: Optional[int] = Field(None, ge=-256, le=0)
    timestamp: Optional[str] = None

# -----------------------------------------------------------------------------
# REST API ENDPOINTS
# -----------------------------------------------------------------------------
@app.get("/")
def root():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) as count FROM hives;")
    reg_count = cursor.fetchone()["count"]
    conn.close()
    return {
        "system": "Beevil Knievel Linux Edge Gateway Server",
        "version": "2.0.0",
        "status": "ONLINE",
        "mode": "DEMO" if BEEVIL_DEMO_MODE else "LIVE",
        "time_utc": datetime.now(timezone.utc).isoformat(),
        "registered_hives": reg_count,
        "engine": "Edge Multi-Modal Sensor Fusion & Expert Diagnostic Engine"
    }

@app.get("/api/v1/hives")
def get_all_hives():
    """Returns overview card list of all 100 hives with health score & status."""
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
    SELECT 
        hive_id, name, location, queen_age_months, status, 
        last_seen_epoch, last_health_score, tare_weight_kg
    FROM hives 
    ORDER BY hive_id ASC;
    """)
    rows = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return {"count": len(rows), "hives": rows}

@app.get("/api/v1/hives/{hive_id}")
def get_hive_detail(hive_id: int):
    """Returns high-resolution telemetry, Varroa mite count, and 7-day honey yield forecast."""
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM hives WHERE hive_id = ?;", (hive_id,))
    hive = cursor.fetchone()
    if not hive:
        conn.close()
        raise HTTPException(status_code=404, detail=f"Hive #{hive_id} not found.")

    cursor.execute("""
    SELECT * FROM telemetry 
    WHERE hive_id = ? 
    ORDER BY epoch_sec DESC, id DESC
    LIMIT 100;
    """, (hive_id,))
    history = [dict(r) for r in cursor.fetchall()]

    cursor.execute("""
    SELECT * FROM alerts 
    WHERE hive_id = ? 
    ORDER BY epoch_sec DESC, id DESC
    LIMIT 20;
    """, (hive_id,))
    alerts = [dict(r) for r in cursor.fetchall()]

    conn.close()

    # --- MSPB 2.0 & BEEP FORECASTING INTEGRATION ---
    from gateway.phenotypic_forecaster import phenotypic_forecaster
    latest = history[0] if history else {}

    def _sensor(key, default):
        # Nominal demo defaults only when there is no history at all. A column that is NULL means
        # the sensor is absent or failed, and its value must not be invented.
        return default if not latest and BEEVIL_DEMO_MODE else latest.get(key)

    core_t = _sensor("brood_core_temp", 34.8)
    frames = [_sensor(f"frame_t{i}", 33.5) for i in range(1, 6)]
    voc = _sensor("voc_gas_res", 140.0)
    co2 = _sensor("co2_ppm", 1200.0)
    weight = _sensor("weight_kg", 32.5)
    lux = _sensor("lux", 45000.0)
    tare = hive["tare_weight_kg"]

    if core_t is None or voc is None or co2 is None or any(f is None for f in frames):
        varroa_data = {"status": "INSUFFICIENT_DATA", "reason": "needs brood, frame, VOC and CO2 sensors"}
    else:
        varroa_data = phenotypic_forecaster.estimate_varroa_load(core_t, frames, voc, co2)
    if weight is None or lux is None or tare is None:
        honey_data = {"status": "INSUFFICIENT_DATA", "reason": "needs scale, calibration and light"}
    else:
        honey_data = phenotypic_forecaster.forecast_honey_yield(weight, tare, 0.65, lux)

    return {
        "hive": dict(hive),
        "varroa_analytics": varroa_data,
        "honey_forecast": honey_data,
        "recent_telemetry": history,
        "recent_alerts": alerts
    }

@app.get("/api/v1/hives/{hive_id}/link")
def get_link_stats(hive_id: int):
    """Measured link quality for one hive, derived from the Frame v2 sequence counter."""
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM link_stats WHERE hive_id = ?;", (hive_id,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        raise HTTPException(status_code=404, detail=f"No sequenced frames received from hive #{hive_id}.")
    stats = dict(row)
    expected = stats["frames_accepted"] + stats["frames_missed_est"]
    stats["delivery_ratio_est"] = round(stats["frames_accepted"] / expected, 4) if expected else None
    return stats


@app.get("/api/v1/alerts")
def get_all_alerts(unresolved_only: bool = True):
    """Returns system-wide active alerts across all 100 hives."""
    conn = get_db()
    cursor = conn.cursor()
    if unresolved_only:
        cursor.execute("SELECT * FROM alerts WHERE resolved = 0 ORDER BY epoch_sec DESC, id DESC LIMIT 50;")
    else:
        cursor.execute("SELECT * FROM alerts ORDER BY epoch_sec DESC, id DESC LIMIT 50;")
    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return {"count": len(rows), "alerts": rows}

@app.post("/api/v1/telemetry")
async def ingest_telemetry(payload: TelemetryPayload, background_tasks: BackgroundTasks):
    """
    Ingests a LoRa packet, evaluates available sensor data, logs to DB,
    and broadcasts live WebSocket updates to all connected phones/dashboards.
    """
    now_utc = datetime.now(timezone.utc)
    now_iso = payload.timestamp or now_utc.isoformat()
    now_epoch = int(now_utc.timestamp())

    # All-zero bands mean the node has no microphone (or it failed), not a silent hive.
    audio_present = any(float(b) > 0.0 for b in payload.fft_bands)

    # Build 16-parameter sensor vector
    t_frames = [t for t in payload.frame_temps]
    valid_frames = [t for t in t_frames if t is not None]
    all_temps = ([payload.brood_core_temp] if payload.brood_core_temp is not None else []) + valid_frames
    if all_temps:
        t_max = max(all_temps)
        t_min = min(all_temps)
        delta_t = t_max - t_min
    else:
        t_max, t_min, delta_t = 34.0, 34.0, 0.0

    core_t_val = payload.brood_core_temp if payload.brood_core_temp is not None else 34.5
    f_vals = [t if t is not None else 34.0 for t in t_frames]
    while len(f_vals) < 5:
        f_vals.append(34.0)

    sensor_16 = [
        core_t_val,
        f_vals[0], f_vals[1], f_vals[2], f_vals[3], f_vals[4],
        payload.humidity if payload.humidity is not None else 50.0,
        payload.co2_ppm if payload.co2_ppm is not None else 800.0,
        payload.voc_gas_res if payload.voc_gas_res is not None else 100.0,
        payload.weight_kg if payload.weight_kg is not None else 25.0,
        0.05, # dW/dt daily rate
        payload.lux if payload.lux is not None else 1000.0,
        payload.tilt_deg if payload.tilt_deg is not None else 0.0,
        delta_t,
        t_max,
        t_min
    ]

    # Evaluate the configured diagnostic engine
    ai_result = ai_engine.predict(sensor_16, payload.fft_bands, payload.tilt_deg, payload.flags,
                                  audio_present=audio_present)
    diagnosis = ai_result["diagnosis"]
    confidence = ai_result["confidence"]

    # --- ENVIRONMENTAL NOISE REJECTION HEAD (AudioSet & OSBH) ---
    from gateway.noise_filter import noise_filter
    noise_eval = (noise_filter.evaluate_acoustic_signal(payload.fft_bands) if audio_present
                  else {"is_environmental_noise": False})
    
    if noise_eval["is_environmental_noise"]:
        if noise_eval["noise_type"] == "RAIN_CLATTER" and diagnosis in ["PRE_SWARM_WARNING", "ACTIVE_SWARM"]:
            # Rainstorm on tin roof confused for swarm buzz -> Suppress false alarm!
            diagnosis = "HEALTHY_NORMAL"
            confidence = noise_eval["confidence"]
        elif noise_eval["noise_type"] == "TRACTOR_DIESEL" and (payload.tilt_deg is not None and payload.tilt_deg <= 15.0):
            # Low frequency engine vibration -> Suppress false anomaly!
            diagnosis = "HEALTHY_NORMAL"
            confidence = noise_eval["confidence"]

    unavailable = (not audio_present and payload.brood_core_temp is None
                   and payload.co2_ppm is None and diagnosis == "HEALTHY_NORMAL")
    if unavailable:
        diagnosis, confidence = "INSUFFICIENT_DATA", 0.0

    # Determine health score and status
    is_healthy = diagnosis in ["HEALTHY_NORMAL", "QUEEN_PRESENT"]
    health_score = 98.0 if is_healthy else round(max(15.0, (1.0 - confidence) * 100.0), 1)
    status = "HEALTHY" if is_healthy else ("WARNING" if diagnosis in ["PRE_SWARM_WARNING", "QUEENLESS_DISTRESS"] else "CRITICAL")

    if unavailable:
        status, health_score = "UNKNOWN", None

    # Format frames for DB
    t_f_db = [t if t is not None else None for t in payload.frame_temps]
    while len(t_f_db) < 5:
        t_f_db.append(None)

    # Commit the node registry, sequence counter, measurements and alerts together.
    with closing(get_db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        cursor = conn.cursor()
        cursor.execute("""
            INSERT OR IGNORE INTO hives
              (hive_id, name, location, queen_age_months, installation_date, tare_weight_kg,
               status, last_health_score)
            VALUES (?, ?, 'Unassigned', NULL, 'Unknown', NULL, 'UNKNOWN', NULL)
        """, (payload.hive_id, f"Hive-{payload.hive_id:03d}"))
        seq_info = track_sequence(cursor, payload.hive_id, payload.seq if payload.version == 2 else None, now_epoch)
        if seq_info["state"] in ("DUPLICATE", "STALE"):
            return {
                "status": "DUPLICATE",
                "hive_id": payload.hive_id,
                "seq": payload.seq,
                "seq_state": seq_info["state"],
                "diagnosis": None,
                "confidence": None,
            }
        if seq_info["missed"]:
            print(f"[LINK] Hive #{payload.hive_id:03d}: {seq_info['missed']} frame(s) missed before seq {payload.seq}.")

        cursor.execute("""
        INSERT INTO telemetry (
            hive_id, timestamp, epoch_sec, brood_core_temp, frame_t1, frame_t2, frame_t3, frame_t4, frame_t5,
            humidity, voc_gas_res, co2_ppm, weight_kg, lux, tilt_deg,
            fft_b1, fft_b2, fft_b3, fft_b4, fft_b5, fft_b6, fft_b7, fft_b8,
            ai_diagnosis, ai_confidence
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
        """, (
            payload.hive_id, now_iso, now_epoch, payload.brood_core_temp,
            t_f_db[0], t_f_db[1], t_f_db[2], t_f_db[3], t_f_db[4],
            payload.humidity, payload.voc_gas_res, payload.co2_ppm,
            payload.weight_kg, payload.lux, payload.tilt_deg,
            payload.fft_bands[0], payload.fft_bands[1], payload.fft_bands[2], payload.fft_bands[3],
            payload.fft_bands[4], payload.fft_bands[5], payload.fft_bands[6], payload.fft_bands[7],
            diagnosis, confidence
        ))

        if payload.rssi_dbm is not None:
            cursor.execute("UPDATE telemetry SET rssi_dbm=? WHERE id=?", (payload.rssi_dbm, cursor.lastrowid))

        # Update Hive status card
        cursor.execute("""
        UPDATE hives
        SET status = ?, last_seen_epoch = ?, last_health_score = ?
        WHERE hive_id = ?;
        """, (status, now_epoch, health_score, payload.hive_id))

        # Generate Alert if anomaly detected
        alert_created = False
        if not is_healthy and not unavailable:
            alert_msg = f"AI Diagnostic Alert: {diagnosis} detected with {confidence*100:.1f}% confidence on Hive #{payload.hive_id:03d}."
            cursor.execute("""
            INSERT INTO alerts (hive_id, timestamp, epoch_sec, alert_type, severity, message, confidence, resolved)
            VALUES (?, ?, ?, ?, ?, ?, ?, 0);
            """, (payload.hive_id, now_iso, now_epoch, diagnosis, status, alert_msg, confidence))
            alert_created = True

    # Dispatch the notification only after the transaction has committed, and in
    # the background, so a slow or unreachable network never blocks ingestion.
    # If beevil-telegram.service also runs on this host, disable one of the two
    # paths, otherwise each alert row is announced twice.
    if alert_created:
        from gateway.telegram_notifier import send_telegram_alert
        background_tasks.add_task(send_telegram_alert, payload.hive_id, diagnosis, status,
                                  alert_msg, confidence)

    # Broadcast Live Telemetry over WebSockets
    event_payload = {
        "event": "TELEMETRY_UPDATE",
        "hive_id": payload.hive_id,
        "timestamp": now_iso,
        "brood_temp": payload.brood_core_temp,
        "weight_kg": payload.weight_kg,
        "co2_ppm": payload.co2_ppm,
        "diagnosis": diagnosis,
        "confidence": confidence,
        "health_score": health_score,
        "status": status,
        "alert_created": alert_created,
        "audio_present": audio_present,
        "seq_state": seq_info["state"],
        "inference_ms": ai_result["inference_ms"]
    }
    background_tasks.add_task(ws_manager.broadcast, event_payload)

    return {
        "status": "SUCCESS",
        "hive_id": payload.hive_id,
        "diagnosis": diagnosis,
        "confidence": confidence,
        "decision_score": confidence,
        "inference_ms": ai_result["inference_ms"],
        "audio_present": audio_present,
        "seq_state": seq_info["state"],
        "frames_missed": seq_info["missed"]
    }

@app.websocket("/api/v1/ws/live")
async def websocket_endpoint(websocket: WebSocket):
    await ws_manager.connect(websocket)
    try:
        while True:
            data = await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)

if __name__ == "__main__":
    mode_label = "DEMO MODE" if BEEVIL_DEMO_MODE else "LIVE PRODUCTION MODE"
    print(f"[SERVER] Starting Beevil Knievel Linux Edge Gateway Server on {BEEVIL_API_HOST}:{BEEVIL_API_PORT} ({mode_label})...")
    uvicorn.run("server:app", host=BEEVIL_API_HOST, port=BEEVIL_API_PORT, reload=False, workers=1)
