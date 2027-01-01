"""Print the signing key of one node, or let a replaced node start again.

    python -m gateway.node_key 12            key for hive 12: type  KEY <key>  in the node's serial port
    python -m gateway.node_key 12 --reset    forget the last counter (after replacing the node of hive 12)

BEEVIL_RADIO_KEY must hold the master key. Make one with: openssl rand -hex 32
"""
import argparse
import os
import sqlite3

from gateway.frame_auth import node_key


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("hive", type=int)
    ap.add_argument("--reset", action="store_true")
    args = ap.parse_args()
    if args.reset:
        from gateway.server import DB_PATH
        with sqlite3.connect(DB_PATH) as c:
            c.execute("DELETE FROM verified_counter WHERE hive=?", (args.hive,))
        print(f"Hive {args.hive}: the next signed frame will be accepted whatever its counter.")
        return
    master = os.getenv("BEEVIL_RADIO_KEY", "")
    if len(master) != 64:
        raise SystemExit("Set BEEVIL_RADIO_KEY to 64 hexadecimal digits first.")
    print(f"KEY {node_key(bytes.fromhex(master), args.hive).hex()}")


if __name__ == "__main__":
    main()
