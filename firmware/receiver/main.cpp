// Receiver for the gateway: a second RAK4631 on USB, using the same radio settings as the node.
//
// Why: the Waveshare HAT carries an Ebyte E22-900T22S, whose own firmware sits between the radio
// and the serial port. Nothing shows that it can receive plain SX1262 packets. This board can,
// because both ends run the same chip and the same code.
//
// Each packet goes to the serial port as frame + CRC-16 + RSSI. On the Raspberry Pi:
//   python -m gateway.lora_receiver --port /dev/ttyACM0 --baud 115200 --version 2 --rssi on
// Build: pio run -e receiver. Compiled only, not tried on a board.
#include <Arduino.h>
#include "../lib/bee_node/convert.h"
#include "../lib/bee_node/radio.h"

static bee::Radio radio;

void setup() {
    pinMode(LED_GREEN, OUTPUT);
    pinMode(LED_BLUE, OUTPUT);
    Serial.begin(115200);
    while (!radio.begin()) {          // blue light: radio not answering
        digitalWrite(LED_BLUE, HIGH); delay(500);
        digitalWrite(LED_BLUE, LOW);  delay(500);
    }
}

void loop() {
    uint8_t frame[64], out[64];
    float rssi = 0;
    const int n = radio.receive(frame, sizeof frame, rssi);
    if (n <= 0) return;               // timeout, or the radio's own checksum failed
    const size_t m = bee::bridge_packet(frame, size_t(n), rssi, out);
    if (!m) return;                   // not one of our frame sizes
    Serial.write(out, m);
    Serial.flush();
    digitalWrite(LED_GREEN, HIGH); delay(20); digitalWrite(LED_GREEN, LOW);
}
