"""Decode FRAMEHEX replies from a text log or stdin. No gateway writes."""
import json
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from gateway.lora_receiver import UartPacketFramer, unpack_lora_payload


def main():
    framer = UartPacketFramer(version=2,rssi=False,crc16=True)
    for line in sys.stdin:
        if not line.startswith("V2CRC "):
            continue
        try:
            raw = bytes.fromhex(line[6:])
        except ValueError:
            raise SystemExit("Invalid hex in FRAMEHEX response")
        result = framer.frame_from_burst(raw)
        if not result:
            raise SystemExit("Invalid length or checksum")
        print(json.dumps(unpack_lora_payload(result[0])))
    if not framer.stats.bursts_ok:
        raise SystemExit("No FRAMEHEX response")


if __name__ == "__main__":
    main()
