"""
Outside delivery of parent messages.

Every message is always kept in the app (the parent's Messages page). On top of that, messages from the school can be
sent to parents who opted in on WhatsApp. The WhatsApp connection is written but ON HOLD: with WHATSAPP_ENABLED=false
(the default) nothing leaves the server and the message is marked {"whatsapp": "off"}.

To switch it on later: create a WhatsApp Business app in Meta, get a permanent access token and the phone number id,
have a template approved whose body is just {{1}}, then set WHATSAPP_ENABLED=true, WHATSAPP_ACCESS_TOKEN,
WHATSAPP_PHONE_NUMBER_ID and WHATSAPP_TEMPLATE_NAME.
"""

import logging
import re
from typing import Dict, List, Optional

import requests
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.db_models import ContactChannelDB, MessageDB, ParentStudentLinkDB

logger = logging.getLogger("predictara.notify")

# WhatsApp template parameters are limited to 1024 characters.
MAX_TEMPLATE_TEXT = 1000


def normalise_phone(raw: Optional[str]) -> Optional[str]:
    """A phone number in the international digits-only form WhatsApp expects, or None. Indian 10-digit numbers get 91."""
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 10 and digits[0] in "6789":
        digits = "91" + digits
    if digits.startswith("0"):
        digits = digits.lstrip("0")
    return digits if 11 <= len(digits) <= 15 else None


class WhatsAppChannel:
    """Sends one template message through the WhatsApp Business Cloud API."""

    def enabled(self) -> bool:
        return bool(settings.WHATSAPP_ENABLED and settings.WHATSAPP_ACCESS_TOKEN and settings.WHATSAPP_PHONE_NUMBER_ID)

    def send(self, phone: str, text: str) -> str:
        """Returns 'sent' or 'failed'. Never raises."""
        url = (f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}/"
               f"{settings.WHATSAPP_PHONE_NUMBER_ID}/messages")
        body = {
            "messaging_product": "whatsapp",
            "to": phone,
            "type": "template",
            "template": {
                "name": settings.WHATSAPP_TEMPLATE_NAME,
                "language": {"code": settings.WHATSAPP_TEMPLATE_LANGUAGE},
                "components": [{"type": "body", "parameters": [{"type": "text", "text": text[:MAX_TEMPLATE_TEXT]}]}],
            },
        }
        try:
            res = requests.post(url, json=body, timeout=15,
                                headers={"Authorization": f"Bearer {settings.WHATSAPP_ACCESS_TOKEN}"})
            if res.status_code < 300:
                return "sent"
            logger.warning("WhatsApp send failed: HTTP %s %s", res.status_code, res.text[:200])
        except requests.RequestException as exc:
            logger.warning("WhatsApp send failed: %s", type(exc).__name__)
        return "failed"


whatsapp = WhatsAppChannel()


def _recipients(db: Session, student_id: str) -> List[ContactChannelDB]:
    parent_ids = [p for (p,) in db.query(ParentStudentLinkDB.parent_id).filter_by(student_id=student_id)]
    if not parent_ids:
        return []
    return db.query(ContactChannelDB).filter(
        ContactChannelDB.user_id.in_(parent_ids), ContactChannelDB.whatsapp_opt_in.is_(True),
        ContactChannelDB.whatsapp_number.isnot(None)).all()


def delivery_plan(db: Session, message: MessageDB) -> Dict[str, object]:
    """What will happen outside the app; stored on the message before the actual sending starts."""
    if message.sender_role == "PARENT":
        return {}
    if not whatsapp.enabled():
        return {"whatsapp": "off"}
    return {"whatsapp": {c.user_id: "queued" for c in _recipients(db, message.student_id)}}


def deliver(message_ids: List[str], student_name_by_id: Dict[str, str]) -> None:
    """Sends queued WhatsApp messages. Runs after the response is sent, with its own database session."""
    if not whatsapp.enabled():
        return
    db = SessionLocal()
    try:
        for mid in message_ids:
            m = db.query(MessageDB).filter_by(id=mid).first()
            if m is None or not isinstance((m.delivery or {}).get("whatsapp"), dict):
                continue
            status = dict(m.delivery["whatsapp"])
            numbers = {c.user_id: c.whatsapp_number for c in _recipients(db, m.student_id)}
            for parent_id in status:
                if parent_id in numbers:
                    text = f"Predictara · {student_name_by_id.get(m.student_id, 'Your child')}: {m.body}"
                    status[parent_id] = whatsapp.send(numbers[parent_id], text)
            m.delivery = {**(m.delivery or {}), "whatsapp": status}
            db.commit()
    except Exception:
        logger.exception("WhatsApp delivery stopped")
        db.rollback()
    finally:
        db.close()
