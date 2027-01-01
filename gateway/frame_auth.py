"""Signed radio frames: 56 bytes = v2 frame + 64-bit counter (little-endian) + 12-byte HMAC-SHA256 tag.

The tag proves which node sent the frame. The counter must grow, so a recorded frame cannot be
played back. The contents are not hidden. firmware/lib/bee_node/sign.h is the other end.

Every node has its own key, made from one master key, so a stolen node reveals only its own.
"""
from hashlib import sha256
import hmac
import struct

from gateway.beevil_spec import PAYLOAD_V2_SIZE

DOMAIN = b"beevil-v2-auth-1\x00"
TAG = 12
SIZE = PAYLOAD_V2_SIZE + 8 + TAG


def node_key(master: bytes, hive: int) -> bytes:
    if len(master) != 32 or not 0 < hive < 65536:
        raise ValueError("Expected a 32-byte master key and a hive number from 1 to 65535")
    return hmac.digest(master, b"beevil-node-key" + struct.pack("<H", hive), sha256)


def sign(frame: bytes, counter: int, key: bytes) -> bytes:
    if len(frame) != PAYLOAD_V2_SIZE or not any(frame[:2]) or len(key) != 32:
        raise ValueError("Expected v2, nonzero hive and a 32-byte key")
    if not 0 < counter < 2**63:
        raise ValueError("Counter exhausted or zero")
    msg = frame + struct.pack("<Q", counter)
    return msg + hmac.digest(key, DOMAIN + msg, sha256)[:TAG]


def check_tag(packet: bytes, key: bytes) -> tuple:
    """The frame and its counter, if the tag is right. The caller must still check the counter."""
    if len(packet) != SIZE:
        raise ValueError("Invalid envelope")
    frame = packet[:PAYLOAD_V2_SIZE]
    counter = int.from_bytes(packet[PAYLOAD_V2_SIZE:-TAG], "little")
    if not hmac.compare_digest(sign(frame, counter, key), packet):
        raise ValueError("Invalid tag")
    return frame, counter


def accept_counter(cursor, hive: int, counter: int) -> bool:
    """True if the counter is new. Call it in the transaction that stores the reading."""
    cursor.execute("CREATE TABLE IF NOT EXISTS verified_counter(hive INTEGER PRIMARY KEY, value INTEGER NOT NULL)")
    cursor.execute("""INSERT INTO verified_counter VALUES (?,?) ON CONFLICT(hive)
                      DO UPDATE SET value=excluded.value WHERE excluded.value > verified_counter.value""",
                   (hive, counter))
    return cursor.rowcount == 1
