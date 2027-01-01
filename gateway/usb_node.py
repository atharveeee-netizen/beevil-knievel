"""Show a node on the dashboard over its USB cable, without any radio.

    python -m gateway.usb_node --port COM5

Use it on the bench and in front of judges when there is only one board. The node must run the
bench or demo build, which prints every frame on the serial port as well as sending it by radio.
"""
import argparse
import json
import logging

from gateway.lora_receiver import forward_to_gateway_api, unpack_lora_payload

logger = logging.getLogger("BeevilUSB")


def reading_from_line(line: str):
    """The reading in one line of serial output, or None if the line holds no frame."""
    try:
        frame = json.loads(line)["frame"]
        return unpack_lora_payload(bytes.fromhex(frame))
    except (ValueError, KeyError, TypeError):
        return None


def main():
    import serial
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", required=True, help="COM5, /dev/ttyACM0 and so on")
    args = ap.parse_args()
    with serial.Serial(args.port, 115200, timeout=10) as port:
        logger.info("Reading %s", args.port)
        while True:
            line = port.readline().decode("utf-8", "replace").strip()
            if not line:
                logger.warning("Nothing received for 10 seconds")
                continue
            reading = reading_from_line(line)
            if reading:
                forward_to_gateway_api(reading)


if __name__ == "__main__":
    main()
