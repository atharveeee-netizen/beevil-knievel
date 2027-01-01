"""Radio receiver service: reads frames from a serial port and posts them to the gateway.

The port belongs to a second RAK4631 running firmware/receiver (recommended), or to a Waveshare HAT
with an Ebyte E22-900T22S, which may not be able to receive the node's packets.

If BEEVIL_RADIO_KEY holds the master key, only signed frames are passed on. Without it, only
unsigned frames are, and anyone nearby with a radio could send false readings.
"""

from binascii import crc_hqx
from dataclasses import dataclass
from queue import Full, Queue
from threading import Event, Thread
import json
import os
import logging
from typing import Dict, Any, Optional
import urllib.request
import urllib.error

# Import canonical spec
from gateway.frame_auth import SIZE as SIGNED_SIZE, check_tag, node_key
from gateway.beevil_spec import (
    PAYLOAD_V1_FORMAT,
    PAYLOAD_V1_SIZE,
    PAYLOAD_V2_FORMAT,
    PAYLOAD_V2_SIZE,
    unpack_payload,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [LoRa-RX] %(message)s"
)
logger = logging.getLogger("BeevilLoRa")

GATEWAY_API_URL = os.getenv("BEEVIL_GATEWAY_URL", "http://127.0.0.1:8000") + "/api/v1/telemetry"

# Retain backward-compatible references
PAYLOAD_FORMAT = PAYLOAD_V1_FORMAT
PAYLOAD_SIZE = PAYLOAD_V1_SIZE


def unpack_lora_payload(raw_bytes: bytes) -> Optional[Dict[str, Any]]:
    """Unpacks binary radio packet (36-byte v2 or 33-byte v1) into JSON telemetry dict."""
    if len(raw_bytes) != PAYLOAD_V1_SIZE and len(raw_bytes) != PAYLOAD_V2_SIZE:
        logger.warning(f"Invalid packet size: expected {PAYLOAD_V2_SIZE} or {PAYLOAD_V1_SIZE} bytes, got {len(raw_bytes)}")
        return None

    parsed = unpack_payload(raw_bytes)
    if parsed is None:
        return None

    # Format fields for API ingestion (preserve None for disconnected/sentinel sensors)
    core_temp = round(parsed["brood_core_temp"], 2) if parsed["brood_core_temp"] is not None else None
    frame_temps = [round(t, 2) if t is not None else None for t in parsed["frame_temps"]]
    humidity = round(parsed["humidity"], 1) if parsed["humidity"] is not None else None
    voc_gas = round(parsed["voc_gas"], 1) if parsed["voc_gas"] is not None else None
    co2_ppm = parsed["co2_ppm"]
    weight_kg = round(parsed["weight_kg"], 2) if parsed["weight_kg"] is not None else None
    lux = parsed["lux"]
    tilt_deg = parsed["tilt_deg"]
    fft_bands = [b / 255.0 for b in parsed["fft_bands"]]

    return {
        "hive_id": parsed["hive_id"],
        "seq": parsed.get("seq") if parsed.get("version", 2) == 2 else None,  # v1 has no counter
        "version": parsed.get("version", 2),
        "flags": 0 if parsed["version"] == 1 and tilt_deg is None else parsed["flags"],
        "brood_core_temp": core_temp,
        "frame_temps": frame_temps,
        "humidity": humidity,
        "voc_gas_res": voc_gas,
        "co2_ppm": co2_ppm,
        "weight_kg": weight_kg,
        "lux": lux,
        "tilt_deg": tilt_deg,
        "fft_bands": [round(f, 4) for f in fft_bands]
    }


def read_radio_frame(raw: bytes, master: Optional[bytes] = None) -> Optional[Dict[str, Any]]:
    """One radio frame as a reading, or None if it is refused.

    The gateway checks that the counter of a signed frame is new, in the transaction that stores it.
    """
    counter = None
    if master and len(raw) != SIGNED_SIZE:
        logger.warning("Unsigned frame refused: BEEVIL_RADIO_KEY is set")
        return None
    if len(raw) == SIGNED_SIZE:
        if not master:
            logger.warning("Signed frame refused: set BEEVIL_RADIO_KEY to check it")
            return None
        try:
            raw, counter = check_tag(raw, node_key(master, int.from_bytes(raw[:2], "little")))
        except ValueError as exc:
            logger.warning("Frame refused: %s", exc)
            return None
    data = unpack_lora_payload(raw)
    if data and counter is not None:
        data["auth_counter"] = counter
    return data


def forward_to_gateway_api(payload_dict: Dict[str, Any]) -> bool:
    """HTTP POST to local FastAPI server."""
    try:
        data_json = json.dumps(payload_dict).encode("utf-8")
        req = urllib.request.Request(
            GATEWAY_API_URL,
            data=data_json,
            headers={"Content-Type": "application/json", "X-API-Key": os.getenv("BEEVIL_API_KEY", "")}
        )
        with urllib.request.urlopen(req, timeout=3.0) as resp:
            if resp.status == 200:
                resp_data = json.loads(resp.read().decode())
                if resp_data.get("status") == "DUPLICATE":
                    logger.info("Hive %s: frame %s not stored again (%s)", payload_dict["hive_id"], payload_dict.get("seq"), resp_data.get("seq_state"))
                else:
                    logger.info("Hive %s: stored, alerts: %s", payload_dict["hive_id"], ", ".join(resp_data.get("alerts") or []) or "none")
                return True
    except urllib.error.URLError as e:
        logger.error(f"Failed to post to local Gateway API: {e}")
    except Exception as e:
        logger.error(f"Unexpected error forwarding packet: {e}")
    return False


# E22 transparent UART mode. RSSI is optional, unsigned byte minus 256 dBm.
UART_BURST_FORMATS = {size + extra: (size, bool(extra))
                      for size in (PAYLOAD_V1_SIZE, PAYLOAD_V2_SIZE, SIGNED_SIZE) for extra in (0, 1)}


@dataclass
class BurstStats:
    bursts_ok: int = 0
    bursts_rejected: int = 0
    bytes_rejected: int = 0
    frames_refused: int = 0
    queue_drops: int = 0
    post_failures: int = 0


class UartPacketFramer:
    """One decision per idle-delimited burst. Length does not prove integrity."""
    def __init__(self, *, version=None, rssi=None, crc16=False):
        if version not in (None, 1, 2):
            raise ValueError("version must be 1, 2 or None")
        self.stats = BurstStats()
        self.crc16 = crc16
        self.formats = {n + (2 if crc16 else 0): (size, has) for n, (size, has) in UART_BURST_FORMATS.items()
                        if (rssi is None or has == rssi) and
                        (version is None or (size == PAYLOAD_V1_SIZE) == (version == 1))}

    def reject(self, n):
        self.stats.bursts_rejected += 1
        self.stats.bytes_rejected += n

    def frame_from_burst(self, burst):
        if len(burst) not in self.formats:
            self.reject(len(burst))
            return None
        size, has = self.formats[len(burst)]
        # Optional software CRC-16/CCITT-FALSE, big-endian before the E22 RSSI.
        # Sender and listener must opt in together. Never fall back on failure.
        if self.crc16 and crc_hqx(burst[:size], 0xffff) != int.from_bytes(burst[size:size+2], "big"):
            self.reject(len(burst))
            return None
        self.stats.bursts_ok += 1
        return bytes(burst[:size]), burst[-1] - 256 if has else None


def run_lora_listener(serial_port=None, baudrate=9600, gap_s=.020, stop_event=None,
                      *, version=None, rssi=None, crc16=False, ready_event=None):
    """Read one byte at a time with a finite timeout. A timed-out read ends the burst.
    Keep HTTP off the reader thread. Let systemd retry failed or disconnected ports.
    """
    import serial
    if not 0 < gap_s <= 1:
        raise ValueError("Set the inter-burst gap in seconds, up to 1 s")
    framer = UartPacketFramer(version=version, rssi=rssi, crc16=crc16)
    master = bytes.fromhex(os.getenv("BEEVIL_RADIO_KEY", "")) or None
    if master and len(master) != 32:
        raise ValueError("BEEVIL_RADIO_KEY must be 64 hexadecimal digits")
    stop = stop_event or Event()
    ports = [serial_port] if serial_port else ["/dev/ttyAMA0", "/dev/ttyS0", "/dev/ttyUSB0", "COM3", "COM4"]
    for port in ports:
        try:
            ser = serial.Serial(port, baudrate=baudrate, timeout=gap_s)
            break
        except serial.SerialException as exc:
            logger.warning("Cannot open %s: %s", port, exc)
    else:
        raise RuntimeError("No accessible UART")

    pending = Queue(maxsize=128)

    def send():
        while True:
            data = pending.get()
            if data is None:
                return
            try:
                if not forward_to_gateway_api(data):
                    framer.stats.post_failures += 1
            except Exception:
                framer.stats.post_failures += 1
                logger.exception("Gateway forwarding failed")

    sender = Thread(target=send, daemon=True)
    sender.start()
    burst = bytearray()
    count = 0
    if ready_event:
        ready_event.set()
    try:
        while not stop.is_set():
            byte = ser.read(1)
            if byte:
                count += 1
                if count <= max(framer.formats):
                    burst.extend(byte)
                continue
            if not count:
                continue
            if count > len(burst):
                framer.reject(count)
            else:
                result = framer.frame_from_burst(burst)
                if result:
                    frame, strength = result
                    data = read_radio_frame(frame, master)
                    if data is None:
                        framer.stats.frames_refused += 1
                    else:
                        if strength is not None:
                            data["rssi_dbm"] = strength
                        try:
                            pending.put_nowait(data)
                        except Full:
                            framer.stats.queue_drops += 1
                            logger.warning("Gateway queue full, dropped burst")
            count = 0
            burst.clear()
    except KeyboardInterrupt:
        logger.info("Listener stopped")
    finally:
        if count:
            framer.reject(count)  # shutdown before an idle delimiter
        ser.close()
        pending.put(None)
        sender.join()
        logger.info("UART statistics: %s", framer.stats)
    return framer.stats


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port")
    parser.add_argument("--baud", type=int, default=9600)
    parser.add_argument("--version", type=int, choices=[1, 2])
    parser.add_argument("--rssi", choices=["on", "off", "auto"], default="auto")
    parser.add_argument("--gap-ms", type=float, default=20)
    parser.add_argument("--crc16", action=argparse.BooleanOptionalAction, default=True,
                        help="Require a CCITT-FALSE trailer before the optional RSSI byte (default). "
                             "Use --no-crc16 only for senders that cannot append it.")
    args = parser.parse_args()
    run_lora_listener(args.port, args.baud, args.gap_ms/1000, version=args.version, crc16=args.crc16,
                      rssi={"auto": None, "on": True, "off": False}[args.rssi])
