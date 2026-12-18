"""Optional internal copy. Generated text has no access to workflow actions."""
import json
import re

import httpx

from .config import ROOT
from .qualification import _model
from .schemas import Qualification
from .security import mask

SERVICES = re.compile(r"\b(website|mobile app|web app|crm|chatbot|automation|dashboard|portal|api|software)\b", re.I)


def summarize(settings, lead):
    q = Qualification.model_validate_json(lead["qualification"])
    facts = q.model_dump(include={"need", "budget", "timeline", "authority"})
    service = SERVICES.search(q.need_detail or q.evidence.get("need", ""))
    if service and q.need == "defined":
        facts["service"] = service.group().lower()
    facts["stage"] = lead["status"]
    base, key, model = _model(settings)
    if not key or not model:
        raise ValueError("Groq unavailable")
    prompt = (ROOT / "prompts/summary_v1.txt").read_text(encoding="utf8")
    response = httpx.post(base + "/chat/completions", timeout=settings.timeout,
        headers={"Authorization": "Bearer " + key},
        json={"model":model, "temperature":0, "max_tokens":800, "messages":[
            {"role":"system", "content":prompt}, {"role":"user", "content":json.dumps(facts)}]})
    response.raise_for_status()
    text = response.json()["choices"][0]["message"]["content"]
    if not isinstance(text, str) or not text.strip() or len(text)>650 or text.strip().startswith(("{","[","`")):
        raise ValueError("Invalid summary")
    return mask(text.strip())
