"""Crash the actual ingestion process at transaction boundaries on disposable WAL files."""
import asyncio
import multiprocessing as mp
import os
import sqlite3
import time
from pathlib import Path

import pytest


def child(db, phase, ready):
    from fastapi import BackgroundTasks
    from gateway import server
    from tests.test_gateway_integrity import v2_frame, unpack_lora_payload
    server.DB_PATH = Path(db)
    server.BEEVIL_DEMO_MODE = False
    server.init_database()
    get_db = server.get_db

    def connection():
        conn = get_db()

        def trace(sql):
            if sql.strip().upper().startswith(phase):
                ready.set()
                time.sleep(60)

        conn.set_trace_callback(trace)
        return conn

    server.get_db = connection
    payload = server.TelemetryPayload(**unpack_lora_payload(v2_frame(seq=33, brood=2900)))
    asyncio.run(server.ingest_telemetry(payload, BackgroundTasks()))
    if phase == "AFTER":
        ready.set()
        time.sleep(60)


@pytest.mark.skipif(os.name != "posix", reason="SIGKILL test")
@pytest.mark.parametrize("phase", ["INSERT INTO TELEMETRY", "INSERT INTO ALERTS", "COMMIT", "AFTER"])
def test_wal_recovery(tmp_path, phase):
    db = tmp_path/"crash.db"
    ctx = mp.get_context("spawn")
    ready = ctx.Event()
    p = ctx.Process(target=child, args=(db,phase,ready))
    p.start()
    try:
        assert ready.wait(30), "writer did not reach transaction boundary"
    finally:
        if p.is_alive():
            p.kill()
        p.join(10)
    assert p.exitcode == -9
    with sqlite3.connect(db) as c:
        assert c.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not c.execute("PRAGMA foreign_key_check").fetchall()
        for table in ("telemetry", "hives", "alerts", "link_stats"):
            assert c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == int(phase == "AFTER")
