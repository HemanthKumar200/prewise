from typing import Literal
from pydantic import BaseModel, Field, ConfigDict, field_validator
import re, unicodedata

Source = Literal["instagram","website"]
Grade = Literal["Hot","Warm","Cold"]
class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")
class Instagram(Strict):
    event_id: str = Field(min_length=1,max_length=128)
    username: str = Field(min_length=1,max_length=80)
    text: str = Field(min_length=1,max_length=6000)
    email: str | None = Field(default=None,max_length=254)
    phone: str | None = Field(default=None,max_length=40)
class Website(Strict):
    submission_id: str = Field(min_length=1,max_length=128)
    name: str = Field(default="",max_length=120)
    message: str = Field(min_length=1,max_length=6000)
    email: str | None = Field(default=None,max_length=254)
    phone: str | None = Field(default=None,max_length=40)
class LeadInput(Strict):
    source: Source
    event_id: str
    message: str
    name: str = ""
    handle: str | None = None
    email: str | None = None
    phone: str | None = None
    @field_validator("message")
    @classmethod
    def normalize(cls,v):
        return unicodedata.normalize("NFKC",v).strip()
    @field_validator("email")
    @classmethod
    def valid_email(cls,v):
        if not v: return None
        v=v.strip().lower()
        return v if re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",v) else None
    @field_validator("phone")
    @classmethod
    def valid_phone(cls,v):
        if not v: return None
        n=re.sub(r"\D","",v)
        if len(n)==10: n="91"+n  # demo assumes India for 10-digit numbers
        return "+"+n if 10<=len(n)<=15 else None
    def identities(self):
        return [k+":"+v for k,v in [("email",self.email),("phone",self.phone),("ig",self.handle)] if v]
    @property
    def key(self): return self.source+":"+self.event_id

def normalize(source: Source, payload: dict) -> LeadInput:
    def contact(text,email,phone):
        # Only explicitly labelled contacts in free text are promoted to identity keys.
        m=re.search(r"(?i)\b(?:my email|email)\s*[:=]\s*([^\s,;]+@[^\s,;]+)",text)
        n=re.search(r"(?i)\b(?:my phone|phone|mobile)\s*[:=]\s*(\+?[\d ()-]{10,20})",text)
        return email or (m.group(1).rstrip(".") if m else None), phone or (n.group(1) if n else None)
    if source=="instagram":
        x=Instagram.model_validate(payload)
        email,phone=contact(x.text,x.email,x.phone)
        return LeadInput(source=source,event_id=x.event_id,message=x.text,handle=x.username.strip().lower().lstrip("@"),email=email,phone=phone)
    x=Website.model_validate(payload)
    email,phone=contact(x.message,x.email,x.phone)
    return LeadInput(source=source,event_id=x.submission_id,message=x.message,name=x.name.strip(),email=email,phone=phone)

class Qualification(Strict):
    need: Literal["defined","interest","out_of_scope","unknown"] = "unknown"
    budget: Literal["confirmed","possible","none","unknown"] = "unknown"
    timeline: Literal["urgent","planned","unknown"] = "unknown"
    authority: Literal["decision_maker","not_decision_maker","unknown"] = "unknown"
    need_detail: str | None = Field(default=None,max_length=300)
    budget_detail: str | None = Field(default=None,max_length=200)
    timeline_detail: str | None = Field(default=None,max_length=200)
    company: str | None = Field(default=None,max_length=120)
    location: str | None = Field(default=None,max_length=120)
    evidence: dict[str,str] = Field(default_factory=dict)
    @field_validator("evidence")
    @classmethod
    def bounded(cls,v):
        allowed={"need","budget","timeline","authority","need_detail","budget_detail","timeline_detail","company","location"}
        if set(v)-allowed or any(len(x)>300 for x in v.values()): raise ValueError("Invalid evidence")
        return v

class Assessment(Strict):
    grade: Grade
    points: int = Field(ge=0,le=100)
    confidence: float = Field(ge=0,le=1)
    reason: str
    signals: dict[str,int]
    missing: list[str]
