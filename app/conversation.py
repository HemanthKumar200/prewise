"""Short-lived, single-offer replies for the synthetic customer journey."""
import hmac
import secrets
from datetime import datetime, timezone, timedelta
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field



class Reply(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    token: str = Field(pattern=r"^[a-f0-9-]{36}[.][a-f0-9]{64}$")
    message: str | None = Field(default=None, min_length=1, max_length=2000)
    slot: Literal["A", "B"] | None = None


class Conversation:
    def __init__(self, workflow):
        self.workflow = workflow
        self.secret = secrets.token_bytes(32)

    def sign(self, action_id):
        mac = hmac.digest(self.secret, action_id.encode(), "sha256").hex()
        return action_id + "." + mac

    def reply(self, data):
        action_id = data.token.split(".")[0]
        if not hmac.compare_digest(data.token, self.sign(action_id)):
            raise HTTPException(403, "This session is invalid or expired")
        rows = self.workflow.crm.rows("SELECT kind,created_at FROM outbox WHERE id=?", (action_id,))
        if not rows or self.expired(rows[0]):
            raise HTTPException(410, "This invitation has expired")
        kind = rows[0]["kind"]
        if kind == "clarification" and data.message and not data.slot:
            message = data.message
        elif kind == "booking_invite" and data.slot and not data.message:
            message = "SELECT DEMO-" + data.slot
        else:
            raise HTTPException(422, "Invalid response for this step")
        return self.present(self.workflow.follow_up(action_id, kind, message))

    @staticmethod
    def expired(action):
        return datetime.fromisoformat(action["created_at"]) + timedelta(minutes=30) <= datetime.now(timezone.utc)

    def present(self, result):
        receipt = {"received": True}
        kind = result["action"]
        if kind not in ("clarification", "booking_invite", "booking_confirmation", "warm_followup"):
            return receipt
        rows = self.workflow.crm.rows("""
            SELECT o.id, o.message, o.created_at, l.status, a.slot_a, a.slot_b,
                   a.selected_slot, a.status AS appointment_status
            FROM outbox o JOIN leads l ON l.id=o.lead_id
            LEFT JOIN appointments a ON a.lead_id=l.id
            WHERE o.event_key=? AND o.kind=? AND o.status='sent'
            AND o.event_key=(SELECT key FROM events WHERE lead_id=l.id
                             ORDER BY created_at DESC LIMIT 1)
        """, (result["event_key"], kind))
        if not rows or self.expired(rows[0]):
            return receipt
        action = rows[0]
        if kind == "booking_confirmation" and action["status"] == "Booked":
            return dict(receipt, step="confirmed", selected=action["selected_slot"])
        if kind == "warm_followup":
            return dict(receipt, step="complete", message=action["message"])
        token = self.sign(action["id"])
        if kind == "clarification" and action["status"] == "Waiting Reply":
            return dict(receipt, step="clarify", message=action["message"], token=token)
        if kind == "booking_invite" and action["status"] == "Booking Pending":
            if action["appointment_status"] == "offered":
                return dict(receipt, step="book", token=token,
                            slots={"A": action["slot_a"], "B": action["slot_b"]})
            if self.workflow.settings.consultation_url.startswith("https://"):
                return dict(receipt, step="scheduler", url=self.workflow.settings.consultation_url)
        return receipt
