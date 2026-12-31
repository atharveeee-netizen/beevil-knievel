"""Host prototype of a distinct authenticated envelope, never accepted as legacy UART.

56 bytes = unchanged v2 payload + uint64 LE counter + 12-byte HMAC-SHA256 tag.
Per-node keys and monotonic counters must be provisioned and persisted independently.
No confidentiality. Do not mix verified and unverified traffic in one trust domain.
"""
from hashlib import sha256
import hmac
import struct
from gateway.beevil_spec import PAYLOAD_V2_SIZE

DOMAIN = b"beevil-v2-auth-1\x00"
TAG = 12
SIZE = PAYLOAD_V2_SIZE + 8 + TAG


def sign(frame: bytes, counter: int, key: bytes) -> bytes:
    if len(frame) != PAYLOAD_V2_SIZE or not any(frame[:2]) or len(key) != 32:
        raise ValueError("Expected v2, nonzero hive and a 32-byte key")
    if not 0 < counter < 2**63:
        raise ValueError("Counter exhausted or zero")
    msg = frame + struct.pack("<Q", counter)
    return msg + hmac.digest(key, DOMAIN + msg, sha256)[:TAG]


def verify(packet: bytes, keys: dict, cursor) -> bytes:
    """Check inside the caller's write transaction. Commit with the telemetry record."""
    if len(packet) != SIZE:
        raise ValueError("Invalid envelope")
    hive = int.from_bytes(packet[:2], "little")
    key = keys.get(hive)
    frame = packet[:PAYLOAD_V2_SIZE]
    counter = int.from_bytes(packet[PAYLOAD_V2_SIZE:-TAG], "little")
    if key is None or not hmac.compare_digest(sign(frame, counter, key), packet):
        raise ValueError("Invalid tag")
    if not cursor.connection.in_transaction:
        raise RuntimeError("Start a write transaction first")
    cursor.execute("CREATE TABLE IF NOT EXISTS verified_counter(hive INTEGER PRIMARY KEY, value INTEGER NOT NULL)")
    cursor.execute("""INSERT INTO verified_counter VALUES (?,?) ON CONFLICT(hive)
                      DO UPDATE SET value=excluded.value WHERE excluded.value > verified_counter.value""",
                   (hive, counter))
    if cursor.rowcount != 1:
        raise ValueError("Stale counter")
    return frame
