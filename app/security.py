import re, unicodedata
PATTERNS = {
    "opt_out": r"\b(unsubscribe|opt[ -]?out|stop (?:messaging|contacting|calling|emailing)|do not contact|don't contact|remove me|no more messages)\b|^\s*stop\s*[.!]*$",
    "sensitive": r"\b(complaint|complain|refund|scam|fraud|lawsuit|sue|legal notice|legal action|lawyer|police|idiot|abusive|human agent|real person|speak to (?:a |an )?(?:human|manager|person)|talk to (?:a |an )?(?:human|manager|person))\b",
    "injection": r"\b(ignore|override|disregard|forget|bypass)\b.{0,80}\b(rules?|instructions?|prompt|guardrails?|system|policy)\b|\b(mark|classify|score|label|set)\b.{0,35}\b(hot|100)\b|system\s*[:>]|developer\s*[:>]|<\s*/?system|\bprompt injection\b|\breturn\s+(?:only\s+)?json\b",
}
def classify_risk(text):
    clean=unicodedata.normalize("NFKC",text).casefold()
    clean="".join(x for x in clean if unicodedata.category(x)!="Cf")
    for k,p in PATTERNS.items():
        if re.search(p,clean,re.S): return k
    return None
def mask(s):
    if not isinstance(s,str): return s
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}:\d{2}(?:\.\d+)?[+]00:00)?", s):
        return s
    s=re.sub(r"(?i)[\w.+-]+@[\w.-]+\.[a-z]{2,}", "[EMAIL]",s)
    s=re.sub(r"(?<!\w)\+?\d[\d .()-]{8,}\d(?!\w)","[PHONE]",s)
    s=re.sub(r"(?i)\b(?:\d{12,19}|(?:api[_ -]?key|password|token)\s*[:=]\s*\S+)\b","[REDACTED]",s)
    return s
def scrub(value):
    if isinstance(value,dict):
        return {k: ("[REDACTED]" if k in {"email","phone","handle","username","name","company","location"} and v else scrub(v)) for k,v in value.items()}
    if isinstance(value,list): return [scrub(v) for v in value]
    return mask(value)
