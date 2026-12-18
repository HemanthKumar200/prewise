"""Customer intake. Return only customer-facing steps, never internal CRM records."""
from collections import deque
from threading import Lock
from time import monotonic
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .schemas import LeadInput
from .security import classify_risk


class Enquiry(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    submission_id: UUID
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(max_length=254)
    phone: str = Field(default="", max_length=40)
    company: str = Field(default="", max_length=120)
    service: Literal["Website", "Mobile app", "CRM", "AI chatbot", "Workflow automation", "Other"]
    budget: int | None = Field(default=None, ge=0, le=999999999, strict=True)
    timeline: Literal["", "This week", "This month", "Next month", "Next quarter", "Later this year"] = ""
    message: str = Field(min_length=1, max_length=3000)

    @field_validator("email")
    @classmethod
    def email_valid(cls, value):
        if not LeadInput.valid_email(value):
            raise ValueError("Enter a valid email address")
        return value

    @field_validator("phone")
    @classmethod
    def phone_valid(cls, value):
        if value and (not LeadInput.valid_phone(value) or any(c not in "+0123456789 ()-" for c in value)):
            raise ValueError("Enter a valid phone number")
        return value

    def website_payload(self):
        # Free-form enquiry text must never act as a booking command.
        parts = ["Project details: " + self.message] if classify_risk(self.message) != "opt_out" else [self.message]
        if classify_risk(self.message) != "opt_out":
            if self.service != "Other":
                parts.append(f"I need a {self.service}.")
            if self.company:
                parts.append(f"Company: {self.company}")
            if self.budget is not None:
                parts.append(f"Budget: INR {self.budget}." if self.budget else "No budget.")
            if self.timeline:
                parts.append(f"Start: {self.timeline}.")
        return dict(submission_id=f"form-{self.submission_id}", name=self.name,
                    email=self.email, phone=self.phone or None, message="\n".join(parts))


class EnquiryLimit:
    """Bound model calls across this single-process synthetic demo."""
    def __init__(self):
        self.requests = deque()
        self.lock = Lock()

    def check(self):
        with self.lock:
            now = monotonic()
            while self.requests and now - self.requests[0] >= 60:
                self.requests.popleft()
            if len(self.requests) >= 10:
                raise HTTPException(429, "Please retry in a minute.", headers={"Retry-After": "60"})
            self.requests.append(now)
