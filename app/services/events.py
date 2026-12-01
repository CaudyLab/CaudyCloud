"""Journal d'événements applicatif."""

import logging

from sqlalchemy.orm import Session

from ..models import Event

logger = logging.getLogger("caudyclood")


def log_event(
    db: Session,
    message: str,
    level: str = "info",
    category: str = "system",
    device_id: int | None = None,
    commit: bool = True,
) -> Event:
    event = Event(level=level, category=category, message=message, device_id=device_id)
    db.add(event)
    if commit:
        try:
            db.commit()
            db.refresh(event)
        except Exception:
            db.rollback()
    else:
        db.flush()
    log = logger.info if level == "info" else logger.warning if level == "warning" else logger.error
    log("[%s] %s", category, message)
    return event