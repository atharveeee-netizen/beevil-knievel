import sqlite3

import pytest

from gateway.frame_auth import SIZE, accept_counter, check_tag, node_key, sign
from tests.test_gateway_integrity import v2_frame

KEY = bytes(range(32))


def test_every_changed_byte_is_rejected():
    packet = sign(v2_frame(), 7, KEY)
    assert len(packet) == SIZE == 56
    assert check_tag(packet, KEY) == (v2_frame(), 7)
    for i in range(len(packet)):
        changed = bytearray(packet)
        changed[i] ^= 1
        with pytest.raises(ValueError):
            check_tag(bytes(changed), KEY)


def test_each_node_has_its_own_key():
    assert node_key(KEY, 1) != node_key(KEY, 2)
    with pytest.raises(ValueError, match="tag"):
        check_tag(sign(v2_frame(1), 7, node_key(KEY, 1)), node_key(KEY, 2))


def test_counter_only_moves_forward_and_survives_a_rollback(tmp_path):
    with sqlite3.connect(tmp_path / "auth.db") as c:
        assert accept_counter(c.cursor(), 1, 7)
        assert not accept_counter(c.cursor(), 1, 7)
        assert not accept_counter(c.cursor(), 1, 6)
        assert accept_counter(c.cursor(), 2, 7)
        c.commit()
        assert accept_counter(c.cursor(), 1, 8)
        c.rollback()  # the reading was not stored, so the same frame may come again
        assert accept_counter(c.cursor(), 1, 8)
