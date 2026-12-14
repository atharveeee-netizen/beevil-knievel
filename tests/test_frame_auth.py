import sqlite3
import pytest
from gateway.frame_auth import sign, verify, SIZE
from tests.test_gateway_integrity import v2_frame


def test_authenticated_envelope_and_replay(tmp_path):
    db = tmp_path/"auth.db"
    keys = {1: bytes(range(32)), 2: bytes(range(32,64))}
    packet = sign(v2_frame(), 7, keys[1])
    assert len(packet) == SIZE == 56
    with sqlite3.connect(db) as c:
        c.execute("BEGIN IMMEDIATE")
        for i in range(len(packet)):
            changed = bytearray(packet)
            changed[i] ^= 1
            with pytest.raises(ValueError):
                verify(bytes(changed),keys,c.cursor())
        with pytest.raises(ValueError):
            verify(packet,{1:keys[2]},c.cursor())
        assert verify(packet,keys,c.cursor()) == v2_frame()
        assert verify(sign(v2_frame(2),7,keys[2]),keys,c.cursor()) == v2_frame(2)
    with sqlite3.connect(db) as c:
        c.execute("BEGIN IMMEDIATE")
        with pytest.raises(ValueError,match="Stale"):
            verify(packet,keys,c.cursor())
        next_packet = sign(v2_frame(),8,keys[1])
        verify(next_packet,keys,c.cursor())
        c.rollback()
        c.execute("BEGIN IMMEDIATE")
        assert verify(next_packet,keys,c.cursor()) == v2_frame()
