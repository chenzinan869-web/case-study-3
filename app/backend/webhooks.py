import hashlib
import hmac
import json
import logging
import os
from typing import Any, Dict

import httpx

logger = logging.getLogger("innovatech.webhooks")

WEBHOOK_URL = os.getenv("WEBHOOK_URL", "http://192.168.56.10:9000/webhook")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "supersecret_hmac_key")


def _sign_payload(raw_body: bytes, secret: str) -> str:
    digest = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


async def dispatch_lifecycle_webhook(event_type: str, employee_data: Dict[str, Any]) -> bool:
    """Send an HMAC-SHA256 signed employee lifecycle event to the NETLAB Ansible receiver."""
    payload = {
        "event": event_type,
        "employee": employee_data,
    }
    raw_body = json.dumps(payload, default=str).encode("utf-8")
    signature = _sign_payload(raw_body, WEBHOOK_SECRET)

    headers = {
        "Content-Type": "application/json",
        "X-Hub-Signature-256": signature,
        "X-Signature-256": signature,
    }

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(WEBHOOK_URL, content=raw_body, headers=headers)
            response.raise_for_status()
            logger.info(
                "Lifecycle webhook delivered",
                extra={"event": event_type, "status_code": response.status_code},
            )
            return True
    except Exception as exc:
        logger.warning(
            "Lifecycle webhook delivery failed",
            extra={"event": event_type, "error": str(exc)},
        )
        return False


# Compatibility aliases if main.py imports a different helper name
send_lifecycle_webhook = dispatch_lifecycle_webhook
trigger_webhook = dispatch_lifecycle_webhook