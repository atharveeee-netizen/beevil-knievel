// Hive node for the RAK4631 on a RAK5005-O base board.
// Reads the nest and frame temperatures and the humidity, runs the cooling alarm and sends a frame.
// A sensor that is missing or fails is sent as "missing", never as a made-up value.

#include <Arduino.h>
#include <Wire.h>
#include <SPI.h>
#include <Adafruit_LittleFS.h>     // included here so that PlatformIO finds the library
#include <InternalFileSystem.h>
#ifdef BEEVIL_PDM_MIC
#include <PDM.h>
#endif
#include <math.h>

#include "hardware_config.h"
#include "battery_config.h"
#include "sensor_config.h"
#include "radio_config.h"
#include "algorithm_config.h"

#include "beevil_spec_gen.h"
#include "../lib/bee_dsp/frame_crc.h"
static_assert(sizeof(BeevilPayloadV2) == 36, "v2 wire layout changed");
typedef BeevilPayloadV2 BeevilLoRaPayload;

typedef struct {
    bool has_tmp117;
    bool has_shtc3;
    bool has_microphone;
    uint8_t ds18b20_count;
    uint16_t presence_mask;
} SensorPresenceState;

static SensorPresenceState g_sensors = {0};
static BeevilLoRaPayload g_telemetry = {0};
static uint32_t g_packet_counter = 0;
static uint32_t g_last_telemetry_ms = 0;

#include "../lib/bee_dsp/cusum.h"
#include "../lib/bee_node/convert.h"
#include "../lib/bee_node/radio.h"
#include "../lib/bee_node/sensors.h"
#include "../lib/bee_node/keystore.h"
static bee::BroodAlarm g_alarm(BROOD_SLACK_C, BROOD_THRESHOLD_CH, (float)BEEVIL_CUSUM_BASELINE_HOURS,
                               BROOD_COLD_C, BROOD_CLEAR_HOURS);
static uint32_t g_alarm_last_ms = 0;

// Radio, humidity sensor and frame probes
static bee::Radio g_radio;
static bool g_radio_ok = false;
static bee::FrameProbes g_probes;
static uint32_t g_tx_ok = 0, g_tx_failed = 0;
static bee::KeyStore g_key;   // frames are signed once a key has been set with the KEY command
#ifdef BEEVIL_PDM_MIC
static bee::Microphone g_mic;
#endif

// Independent timing on every node: random numbers from the chip's own noise source
static uint32_t randomWord() {
    uint32_t v = 0;
    NRF_RNG->TASKS_START = 1;
    for (int i = 0; i < 4; ++i) {
        NRF_RNG->EVENTS_VALRDY = 0;
        while (!NRF_RNG->EVENTS_VALRDY) {}
        v = v << 8 | (NRF_RNG->VALUE & 0xFF);
    }
    NRF_RNG->TASKS_STOP = 1;
    return v;
}

// Battery charge in percent, from its voltage
float calculateBatterySoC(float vbat_mv, float die_temp_c) {
    float v_comp = vbat_mv + (VBAT_TEMP_BASELINE_C - die_temp_c) * VBAT_TEMP_COEFF_MV_PER_C;
    if (v_comp >= VBAT_MAX_FULL_MV) return 100.0f;
    if (v_comp <= VBAT_MIN_EMPTY_MV) return 0.0f;

    if (v_comp > OCV_PT_90_MV) return 90.0f + (v_comp - OCV_PT_90_MV) / (VBAT_MAX_FULL_MV - OCV_PT_90_MV) * 10.0f;
    if (v_comp > OCV_PT_70_MV) return 70.0f + (v_comp - OCV_PT_70_MV) / (OCV_PT_90_MV - OCV_PT_70_MV) * 20.0f;
    if (v_comp > OCV_PT_40_MV) return 40.0f + (v_comp - OCV_PT_40_MV) / (OCV_PT_70_MV - OCV_PT_40_MV) * 30.0f;
    if (v_comp > OCV_PT_20_MV) return 20.0f + (v_comp - OCV_PT_20_MV) / (OCV_PT_40_MV - OCV_PT_20_MV) * 20.0f;
    if (v_comp > OCV_PT_10_MV) return 10.0f + (v_comp - OCV_PT_10_MV) / (OCV_PT_20_MV - OCV_PT_10_MV) * 10.0f;
    return (v_comp - VBAT_MIN_EMPTY_MV) / (OCV_PT_10_MV - VBAT_MIN_EMPTY_MV) * 10.0f;
}

// The rule itself is bee::BroodAlarm in lib/bee_dsp/cusum.h, which the host tests compile
// and replay unchanged. Returns true while the nest is cooling or cold.
bool updateBroodAlarm(float brood_temp_c) {
    if (bee::BroodAlarm::plausible(brood_temp_c)) {
        const uint32_t now = millis();
        g_alarm.update(brood_temp_c, (float)(now - g_alarm_last_ms) / 3600000.0f * ALARM_TIME_SCALE);
        g_alarm_last_ms = now;
    }
    return g_alarm.state != bee::BroodAlarm::OK;
}

// Readings
float readPhysicalDieTemp() {
    NRF_TEMP->TASKS_START = 1;
    uint32_t timeout = 10000;
    while (NRF_TEMP->EVENTS_DATARDY == 0 && --timeout > 0);
    NRF_TEMP->EVENTS_DATARDY = 0;
    int32_t raw = NRF_TEMP->TEMP;
    NRF_TEMP->TASKS_STOP = 1;
    return (float)raw * 0.25f;
}

float readPhysicalBatteryMillivolts() {
    analogReadResolution(12);
    return (float)analogRead(PIN_VBAT_SENSE) * ADC_FULL_SCALE_MV / ADC_COUNTS * VBAT_DIVIDER_RATIO;
}

float readPhysicalTMP117() {
    Wire.beginTransmission(I2C_ADDR_TMP117);
    Wire.write(0x00); // Temperature Result Register
    if (Wire.endTransmission() != 0) return -9999.0f;
    if (Wire.requestFrom(I2C_ADDR_TMP117, (uint8_t)2) != 2) return -9999.0f;
    int16_t raw = (int16_t)((Wire.read() << 8) | Wire.read());
    return (float)raw * 0.0078125f; // 7.8125 mC per LSB
}

// Look for the sensors and the radio
void scanBuses() {
    Serial.println(F("\nSensors"));
    g_sensors = {};
    for (uint8_t addr = 1; addr < 127; addr++) {
        Wire.beginTransmission(addr);
        if (Wire.endTransmission() != 0) continue;
        if (addr == I2C_ADDR_TMP117) g_sensors.has_tmp117 = true;
        else Serial.printf("  I2C 0x%02X  a device answers, not used by this firmware\n", addr);
    }
    Serial.printf("  TMP117      %s\n", g_sensors.has_tmp117 ? "found" : "not found");

    // The SHTC3 sleeps and does not answer a plain scan, so it is asked for a reading.
    float t_air, rh;
    g_sensors.has_shtc3 = bee::Shtc3::read(t_air, rh);
    if (g_sensors.has_shtc3) Serial.printf("  SHTC3       found, %.2f C, %.1f %%RH\n", t_air, rh);
    else                     Serial.println(F("  SHTC3       not found"));

    g_probes.begin();
    g_sensors.ds18b20_count = g_probes.count;
    Serial.printf("  DS18B20     %u found\n", g_sensors.ds18b20_count);

#ifdef BEEVIL_PDM_MIC
    uint8_t test_bands[8];
    g_sensors.has_microphone = g_mic.capture(test_bands);
    Serial.printf("  Microphone  %s\n", g_sensors.has_microphone ? "found" : "not found");
#else
    Serial.println(F("  Microphone  not in this build"));
#endif

    const float die_t = readPhysicalDieTemp();
    const float vbat = readPhysicalBatteryMillivolts();
    Serial.printf("  Chip        %.2f C\n  Battery     %.0f mV, about %.0f%%\n", die_t, vbat, calculateBatterySoC(vbat, die_t));

    g_radio_ok = g_radio.begin();
    Serial.printf("  Radio       %s (code %d)\n\n", g_radio_ok ? "ready" : "does not answer", g_radio.error);

    if (g_sensors.has_tmp117)        g_sensors.presence_mask |= PRESENCE_FLAG_TMP117;
    if (g_sensors.ds18b20_count > 0) g_sensors.presence_mask |= PRESENCE_FLAG_DS18B20;
    if (g_sensors.has_microphone)    g_sensors.presence_mask |= PRESENCE_FLAG_INMP441;   // the flag for any microphone
}

void printBootBanner() {
    Serial.printf("\nBeevil Knievel node, hive %d, built %s %s\n", BEEVIL_HIVE_ID, __DATE__, __TIME__);
    const uint32_t reset_reason = NRF_POWER->RESETREAS;
    NRF_POWER->RESETREAS = 0xFFFFFFFF;
    Serial.printf("Last reset: %s (0x%08lX)\n",
                  reset_reason & 0x01 ? "reset pin" : reset_reason & 0x02 ? "watchdog" :
                  reset_reason & 0x04 ? "software" : reset_reason == 0 ? "power on" : "other", (unsigned long)reset_reason);
#ifdef BEEVIL_DEMO_ALARM
    Serial.println(F("DEMO BUILD: the alarm clock runs 60 times faster than in a hive"));
#endif
    Serial.printf("Radio frames: %s\n", g_key.ready ? "signed" : g_key.present ? "blocked, the key cannot be stored" : "not signed, no key set");
}

// Measure, run the alarm, send the frame and print the report
void dispatchTelemetry() {
    g_packet_counter++;
    uint32_t now = millis();

    float die_t = readPhysicalDieTemp();
    float vbat = readPhysicalBatteryMillivolts();
    float soc = calculateBatterySoC(vbat, die_t);

    // Nest temperature and the cooling alarm. The TMP117 is used when fitted, otherwise the warmest
    // DS18B20 frame probe. Missing or failed sensors are sent as -9999, never replaced by the chip's
    // own temperature. A failed reading leaves the alarm in its last state.
    int16_t frame_temps[5];
    g_probes.read(frame_temps);
    memcpy(g_telemetry.frame_temps_c_x100, frame_temps, sizeof frame_temps);
    float nest_c = bee::warmest_probe(frame_temps);
    g_telemetry.brood_core_temp_c_x100 = -9999;
    if (g_sensors.has_tmp117) {
        nest_c = readPhysicalTMP117();
        g_telemetry.brood_core_temp_c_x100 = bee::temp_field(nest_c);
    }
    const bool cooling = updateBroodAlarm(nest_c);

    g_telemetry.hive_id = BEEVIL_HIVE_ID;
    g_telemetry.seq     = (uint16_t)(g_packet_counter & 0xFFFF);
    
    // Humidity from the SHTC3. The fields after it have no driver and always carry "missing".
    float t_air = NAN, rh = NAN;
    g_telemetry.humidity_pct_x100 = g_sensors.has_shtc3 && bee::Shtc3::read(t_air, rh) ? bee::humidity_field(rh) : 0xFFFF;
    g_telemetry.voc_gas_kohm_x10  = 0xFFFF;
    g_telemetry.co2_ppm           = 0xFFFF;
    g_telemetry.weight_kg_x100    = 0xFFFF;
    g_telemetry.lux               = 0xFFFF;
    g_telemetry.tilt_deg          = 0xFF;

    // Sound bands: zero without a microphone
    uint8_t bands[8] = {0};
#ifdef BEEVIL_PDM_MIC
    if (!g_sensors.has_microphone || !g_mic.capture(bands)) memset(bands, 0, sizeof bands);
#endif
    memcpy(g_telemetry.fft_energy_bands, bands, sizeof bands);

    g_telemetry.flags = 0;
    if (cooling) g_telemetry.flags |= ALERT_FLAG_BROOD_COOLING;
#ifdef BEEVIL_DEMO_ALARM
    g_telemetry.flags |= STATUS_FLAG_DEMO;
#endif
    if (soc < LOW_BATTERY_ALERT_SOC_PCT) g_telemetry.flags |= ALERT_FLAG_LOW_BATTERY_SOC;

    // Radio: the 36-byte frame, signed when the node has a key. A node that has a key but cannot store
    // its boot count sends nothing, because its counter could repeat. The radio adds its own checksum.
    const uint8_t* const frame = reinterpret_cast<const uint8_t*>(&g_telemetry);
    if (g_radio_ok) {
        uint8_t packet[bee::SIGNED_SIZE];
        bool sent = false;
        if (g_key.ready) { g_key.sign(frame, packet); sent = g_radio.send(packet, sizeof packet); }
        else if (!g_key.present) sent = g_radio.send(frame, sizeof g_telemetry);
        if (sent) g_tx_ok++;
        else g_tx_failed++;
    }

    // One line of JSON on USB
    Serial.print(F("{\"packet\":"));
    Serial.print(g_packet_counter);
    Serial.print(F(",\"uptime_ms\":"));
    Serial.print(now);
    Serial.print(F(",\"source\":\"REAL_SILICON\""));
    Serial.print(F(",\"die_temp_c\":"));
    Serial.print(die_t, 2);
    Serial.print(F(",\"vbat_mv\":"));
    Serial.print((int)vbat);
    Serial.print(F(",\"soc_pct\":"));
    Serial.print(soc, 1);
    Serial.print(F(",\"cusum_drift\":"));
    Serial.print(g_alarm.score, 3);
    Serial.print(F(",\"tmp117_c\":"));
    if (g_telemetry.brood_core_temp_c_x100 != -9999) Serial.print(g_telemetry.brood_core_temp_c_x100 / 100.0f, 2); else Serial.print(F("null"));
    Serial.print(F(",\"humidity_pct\":"));
    if (g_telemetry.humidity_pct_x100 != 0xFFFF) Serial.print(g_telemetry.humidity_pct_x100 / 100.0f, 2); else Serial.print(F("null"));
    Serial.print(F(",\"tx_ok\":"));
    Serial.print(g_tx_ok);
    Serial.print(F(",\"tx_failed\":"));
    Serial.print(g_tx_failed);
    Serial.print(F(",\"presence_mask\":"));
    Serial.print(g_sensors.presence_mask);
    static const char* const states[] = {"OK", "COOLING", "COLD"};
    Serial.printf(",\"nest_from\":\"%s\",\"alarm\":\"%s\",\"signed\":%s,\"frame\":\"",
                  g_sensors.has_tmp117 ? "TMP117" : g_sensors.ds18b20_count ? "DS18B20" : "NONE",
                  states[g_alarm.state], g_key.ready ? "true" : "false");
    for (size_t i = 0; i < sizeof g_telemetry; ++i) Serial.printf("%02X", unsigned(frame[i]));
    Serial.print(F("\""));
#ifdef BEEVIL_PDM_MIC
    Serial.print(F(",\"sound_db\":"));
    if (isfinite(g_mic.level_db)) Serial.print(g_mic.level_db, 2); else Serial.print(F("null"));
#endif
#ifdef BEEVIL_DEMO_ALARM
    Serial.print(F(",\"status\":\"DEMO_60X\""));
#else
    Serial.print(F(",\"status\":\"BENCH_PROTOTYPE\""));
#endif
    Serial.println(F("}"));
}

// Commands typed on the USB serial port
void handleCommands() {
    if (Serial.available() > 0) {
        String cmd = Serial.readStringUntil('\n');
        cmd.trim();
        cmd.toUpperCase();

        if (cmd == "PING") {
            Serial.println(F("PONG"));
        } else if (cmd == "BOOT") {
            printBootBanner();
        } else if (cmd == "SCAN") {
            scanBuses();
        } else if (cmd == "ALARM") {
            static const char* const names[] = {"OK", "COOLING", "COLD"};
            Serial.printf("[ALARM] Score=%.3f C*h | Baseline=%.2f C | Slack=%.2f C | State=%s\n",
                          g_alarm.score, g_alarm.baseline_mean, g_alarm.slack_k, names[g_alarm.state]);
        } else if (cmd == "TELEMETRY") {
            dispatchTelemetry();
        } else if (cmd == "FRAMEHEX") {
            // Snapshot only. Do not advance the sequence or tick CUSUM.
            if (!g_packet_counter) {
                Serial.println(F("NO_SAMPLE"));
            } else {
                const uint8_t* bytes = reinterpret_cast<const uint8_t*>(&g_telemetry);
                Serial.print(F("V2CRC "));
                for (size_t i = 0; i < sizeof(g_telemetry); ++i)
                    Serial.printf("%02X", unsigned(bytes[i]));
                Serial.printf("%04X\n", unsigned(bee::crc16(bytes, sizeof(g_telemetry))));
            }
        } else if (cmd.startsWith("KEY ")) {
            // KEY <64 hex digits> from: python -m gateway.node_key <hive number>
            Serial.println(g_key.set(cmd.c_str() + 4) ? F("[KEY] Stored. Radio frames are signed from now on.")
                                                      : F("[KEY] Rejected: 64 hexadecimal digits needed, or flash failed."));
        } else if (cmd == "HELP") {
            Serial.println(F("Commands: PING, BOOT, SCAN, ALARM, TELEMETRY, FRAMEHEX, KEY <hex>, HELP"));
        } else {
            Serial.printf("Unknown command: '%s'. Type 'HELP' for command list.\n", cmd.c_str());
        }
    }
}

void setup() {
    pinMode(LED_GREEN, OUTPUT);
    pinMode(LED_BLUE, OUTPUT);
    pinMode(WB_IO2, OUTPUT);

    digitalWrite(LED_GREEN, LOW);
    digitalWrite(LED_BLUE, LOW);
    digitalWrite(WB_IO2, HIGH); // Power 3V3 sensor rail

    Serial.begin(115200);
    uint32_t t0 = millis();
    while (!Serial && (millis() - t0 < 2500));

    g_key.begin();
    printBootBanner();

    Wire.begin();
    Wire.setClock(400000); // 400 kHz Fast I2C

    scanBuses();

    Serial.println(F("Ready. Type HELP for the commands."));
}

void loop() {
#ifdef BEEVIL_FIELD_MODE
    // Field build: wake, measure, send, then sleep with the radio off and the sensor rail
    // switched off. delay() lets the processor sleep. The sleep current has not been measured.
    digitalWrite(WB_IO2, HIGH);
    delay(50);                       // supply settles, sensors start
    Wire.begin();
    if (g_radio_ok) g_radio.wake();
    dispatchTelemetry();
    if (g_radio_ok) g_radio.sleep();
    Wire.end();
    digitalWrite(WB_IO2, LOW);
    delay(bee::jittered_ms(NOMINAL_TELEMETRY_INTERVAL_MS, randomWord()));
#else
    handleCommands();

    const uint32_t now = millis();
    if (now - g_last_telemetry_ms >= BENCHMARK_TELEMETRY_INTERVAL_MS) {
        g_last_telemetry_ms = now;

        digitalWrite(LED_GREEN, HIGH);
        dispatchTelemetry();
        digitalWrite(LED_GREEN, LOW);
    }
#endif
}
