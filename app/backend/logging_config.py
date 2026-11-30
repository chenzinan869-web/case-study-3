import json
import logging
import sys
from datetime import datetime, timezone


class JsonStdoutFormatter(logging.Formatter):
    """Structured JSON formatter ingested by Azure Monitor ContainerLogV2."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "service": "innovatech-hr-backend",
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key in ("actor", "roles", "target_user", "action", "status_code", "webhook_status"):
            if hasattr(record, key):
                payload[key] = getattr(record, key)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging() -> logging.Logger:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonStdoutFormatter())

    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(logging.INFO)

    for noisy in ("uvicorn.access", "httpx"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    return logging.getLogger("innovatech.hr")