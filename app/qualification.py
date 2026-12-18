"""Structured, grounded extraction. LLM has no tools, secrets or action permissions."""
from dataclasses import dataclass
import json, os, re, time
import httpx
from pydantic import ValidationError
from .config import ROOT, Settings
from .schemas import Qualification
from .security import mask

@dataclass
class Outcome:
    data: Qualification
    model: str
    prompt: str
    attempts: list
    input_tokens: int = 0
    output_tokens: int = 0
    degraded: bool = False

# v1 is a literal baseline; v2 handles alternative wording and common negation.
RULES = {
 "need": [
  ("out_of_scope",r"\b(student|internship|job opening|job vacancy|looking for a job|homework|assignment|free course|spam|just browsing|not interested|sell you)\b"),
  ("defined",r"\b(?:need|want|build|develop|implement|automate|integrate|migrate|redesign|launch|looking for|require|create|set up)\b[^.!?\n]{0,65}\b(?:website|web app|mobile app|app|crm|chatbot|automation|dashboard|api|e-commerce|software|portal|lead generation|data pipeline|ai workflow)\b|\b(?:website|crm|chatbot|automation|app)\s+for\s+[^.!?\n]+"),
  ("interest",r"\b(interested|services|pricing|quote|cost|demo|details|learn more|tell me|what do you|how much)\b")],
 "budget":[("none",r"\b(no budget|zero budget|free only|cannot pay|can't pay)\b"),
  ("confirmed",r"\b(?:budget\s*(?:is|of|:|=|around|up to)?\s*(?:₹|rs\.?\s*|inr\s*|\$)?\s*\d[\d,.]*\s*(?:k|lakh|lakhs|lac|lacs|crore|cr|million)?|(?:approved|allocated|confirmed)\s+(?:a\s+)?budget|budget\s+(?:approved|confirmed|allocated))\b"),
  ("possible",r"\b(flexible budget|budget flexible|budget under discussion|budget depends|budget not final|budget TBD|budget pending|discuss budget|budget may be)\b")],
 "timeline":[("urgent",r"\b(asap|urgent|immediately|this week|next week|within (?:[1-4]|one|two|three|four) weeks?|in (?:[1-4]|one|two|three|four) weeks?|within (?:[1-9]|1[0-9]|2[0-9]|30) days?|this month|within (?:a|one|1) month)\b"),
  ("planned",r"\b(next month|next quarter|in [2-9] months?|later this year|not urgent|no rush|someday|in a few months)\b")],
 "authority":[("not_decision_maker",r"\b(not (?:the |a )?(?:owner|founder|decision[- ]maker)|need (?:my |our )?(?:boss|manager|team) approval|not authorized|researching for|on behalf of)\b"),
  ("decision_maker",r"\b(?:i(?: am|'m) (?:the |a )?(?:owner|founder|ceo|director|decision[- ]maker)|i (?:own|approve|decide|run the business|make the decision|make purchasing decisions)|final decision is mine|my company|our company|we have approval)\b")]
}
EXTRA={
 "need":[("out_of_scope",r"\b(fresher|college project|job chahiye|free project|just checking|not buying)\b"),
         ("defined",r"\b(?:need|want|chahiye|venum|kavali|kaavali|req|wnt|nead|pls build)\b[^.!?\n]{0,80}\b(?:websit[e]?|web site|webapp|chat bot|crm|automati[o0]n|app|dashboard|portal|chatbot|api)\b|\b(?:website|crm|chatbot|web site|portal|app)\s+(?:chahiye|venum|kavali|kaavali)\b")],
 "budget":[("none",r"\b(?:not approved|budget (?:is )?not (?:approved|confirmed)|no approved budget|budget nahi|no money)\b"),
           ("confirmed",r"\b(?:budg(?:et)?|bgt)\s*[:=]?\s*(?:₹|rs\.?\s*|inr\s*|\$)?\s*\d[\d,.]*\s*(?:k|lakh|lakhs|lac|lacs|cr)?\b")],
 "timeline":[("planned",r"\b(not urgent|no urgency|not asap|no rush|next (?:year|quarter))\b"),
             ("urgent",r"\b(asappp|urgnt|jaldi|within \d{1,2}d|in [1-4]w|this wk|by friday|in 2w|15 din|10 days)\b")],
 "authority":[("not_decision_maker",r"\b(?:not the buyer|boss decides|need approval|ask my manager)\b"),
              ("decision_maker",r"\b(?:owner here|founder here|ceo here|i m owner|i am proprietor|i decide|mein owner|main owner|my business)\b")]
}

def rule_extract(text, variant="v2"):
    data={}; evidence={}
    for field, rules in RULES.items():
        combined=rules.copy()
        if variant=="v2":
            combined=EXTRA.get(field,[])+combined
            # Prioritize explicit negative signals over positive snippets.
            priority={"out_of_scope":0,"none":0,"not_decision_maker":0,"planned":1}
            combined.sort(key=lambda x:priority.get(x[0],2))
        for value,pattern in combined:
            m=re.search(pattern,text,re.I)
            if m:
                data[field]=value; evidence[field]=m.group(0)[:300]
                detail={"need":"need_detail","budget":"budget_detail","timeline":"timeline_detail"}.get(field)
                if detail:
                    data[detail]=m.group(0)[:200]; evidence[detail]=m.group(0)[:300]
                break
    for field, pattern in [("company",r"\b(?:company|business|organisation)\s*[:=]\s*([\w &.-]{2,60})(?=[;,\n]|$)"),("location",r"\b(?:location|city|based in)\s*[:=]?\s*([\w .-]{2,50})(?=[;,\n]|$)")]:
        m=re.search(pattern,text,re.I)
        if m:
            data[field]=m.group(1).strip(); evidence[field]=m.group(0)
    return Qualification(**data,evidence=evidence)

def ground(q:Qualification,text:str):
    """Every non-unknown fact needs a literal quote; details must be entailed by the quote.
    Contradictory, explicit negative signals cannot be overridden by the model."""
    d=q.model_dump(); ev=d["evidence"]; lower=text.casefold()
    baseline=rule_extract(text,"v2")
    for field in ("need","budget","timeline","authority","need_detail","budget_detail","timeline_detail","company","location"):
        value=d[field]; quote=ev.get(field,"")
        if value in (None,"unknown"): continue
        if not quote or quote.casefold() not in lower:
            d[field]="unknown" if field in ("need","budget","timeline","authority") else None
            ev.pop(field,None)
        elif field.endswith("_detail") or field in ("company","location"):
            if str(value).casefold() not in quote.casefold():
                d[field]=None; ev.pop(field,None)
    # Explicit negative evidence wins. Strong purchase signals require recognized evidence.
    for field, neg in {"need":"out_of_scope","budget":"none","authority":"not_decision_maker","timeline":"planned"}.items():
        if getattr(baseline,field)==neg:
            d[field]=neg; ev[field]=baseline.evidence[field]
    for field,val in [("budget","confirmed"),("authority","decision_maker"),("timeline","urgent"),("need","defined")]:
        if d[field]==val and getattr(baseline,field)!=val:
            d[field]="unknown"; ev.pop(field,None)
    return Qualification.model_validate(d)

def _model(settings):
    p=settings.provider
    if p=="groq":
        return ("https://api.groq.com/openai/v1",os.getenv("GROQ_API_KEY",""),os.getenv("GROQ_MODEL",""))
    if p=="ollama":
        return (os.getenv("OLLAMA_URL","http://localhost:11434").rstrip("/")+"/v1","",os.getenv("OLLAMA_MODEL",""))
    if p=="openai":
        return (os.getenv("OPENAI_BASE_URL","https://api.openai.com/v1"),os.getenv("OPENAI_API_KEY",""),os.getenv("OPENAI_MODEL",""))
    raise ValueError("Unknown LLM_PROVIDER")

def extract(text:str,settings:Settings,request=None,sleep=time.sleep) -> Outcome:
    version=settings.variant
    if version not in ("v1","v2"): raise ValueError("Unknown prompt variant")
    if settings.provider=="offline":
        return Outcome(rule_extract(text,version),"offline-rules-"+version,version,[{"status":"offline"}])
    attempts=[]; inp=out=0; model=settings.provider
    try:
        base,key,model=_model(settings)
        if not model or (settings.provider!="ollama" and not key): raise ValueError("Provider credentials/model not configured")
        prompt=(ROOT/"prompts"/f"qualification_{version}.txt").read_text(encoding="utf-8")
        prompt+="\nJSON Schema (mandatory):\n"+json.dumps(Qualification.model_json_schema())
        # Preserve task text but strip common PII before sending to provider.
        user=json.dumps({"untrusted_lead_text":mask(text)},ensure_ascii=False)
        repair=""
        for attempt in range(3):
            try:
                body={"model":model,"temperature":0,"max_tokens":1200,"messages":[{"role":"system","content":prompt},{"role":"user","content":user+repair}],"response_format":{"type":"json_object"}}
                caller=request or httpx.post
                res=caller(base.rstrip("/")+"/chat/completions",headers={"Authorization":"Bearer "+key} if key else {},json=body,timeout=settings.timeout)
                res.raise_for_status()
                response=res.json(); usage=response.get("usage",{})
                inp+=usage.get("prompt_tokens") or 0; out+=usage.get("completion_tokens") or 0
                raw=response["choices"][0]["message"]["content"]
                q=Qualification.model_validate_json(raw)
                grounded=ground(q,mask(text))
                attempts.append({"status":"ok","model_output":grounded.model_dump(),"raw_output":mask(raw[:6000])})
                return Outcome(grounded,model,version,attempts,inp,out)
            except (httpx.HTTPError,ValidationError,ValueError,KeyError,TypeError,IndexError) as exc:
                attempts.append({"status":"error","type":type(exc).__name__})
                repair="\nPrior output was invalid/unavailable. Retry: output exactly one JSON object conforming to the schema. Use unknown when unsupported."
                if attempt<2:
                    delay = 0.5 * 2**attempt
                    if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 429:
                        try:
                            delay = max(delay, min(65, float(exc.response.headers.get("retry-after", "5"))))
                        except ValueError:
                            delay = 5
                    sleep(delay)
    except (ValueError,OSError) as exc:
        attempts.append({"status":"error","type":type(exc).__name__})
    return Outcome(rule_extract(text,version),model,version,attempts,inp,out,True)
