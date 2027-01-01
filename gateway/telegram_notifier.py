"""Send an alert to Telegram. Without a bot token the alert is only logged."""
import json
import logging
import os
import urllib.request

logger = logging.getLogger("BeevilTelegram")
TOKEN = os.getenv("BEEVIL_TELEGRAM_TOKEN", "")
CHAT_ID = os.getenv("BEEVIL_TELEGRAM_CHAT_ID", "")


def send_telegram_alert(hive_id: int, alert_type: str, severity: str, text: str) -> bool:
    """True if Telegram accepted the message."""
    if not (TOKEN and CHAT_ID):
        logger.info("Hive %d: %s (%s). Telegram is not set up.", hive_id, text, severity)
        return False
    body = json.dumps({"chat_id": CHAT_ID, "text": f"Hive {hive_id}: {text}\n{severity.capitalize()} alert from the Beevil Knievel gateway."}).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{TOKEN}/sendMessage", data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status == 200
    except Exception as exc:
        logger.error("Telegram message failed: %s", type(exc).__name__)  # the address holds the token, so it is not logged
        return False
