from .schemas import Assessment, LeadInput, Qualification

def assess(q:Qualification, reachable:bool, degraded=False, risk=None) -> Assessment:
    signals={
        "need":{"defined":30,"interest":15,"out_of_scope":0,"unknown":0}[q.need],
        "budget":{"confirmed":25,"possible":10,"none":0,"unknown":0}[q.budget],
        "timeline":{"urgent":20,"planned":10,"unknown":0}[q.timeline],
        "authority":{"decision_maker":15,"not_decision_maker":0,"unknown":0}[q.authority],
        "contact":10 if reachable else 0,
    }
    points=sum(signals.values())
    missing=[x for x in ("need","budget","timeline","authority") if getattr(q,x)=="unknown"]
    if not reachable: missing.append("contact")
    confidence=round(min(0.98,0.42+0.13*(5-len(missing))),2)
    if q.need=="out_of_scope": confidence=max(confidence,0.92)
    if degraded or risk: confidence=min(confidence,0.45)
    grade="Hot" if points>=75 and q.need=="defined" and q.budget=="confirmed" and q.timeline=="urgent" else "Warm" if points>=40 else "Cold"
    if q.need=="out_of_scope" or risk: grade="Cold"
    reason=f"{points}/100: "+", ".join(f"{k}={v}" for k,v in signals.items())
    if grade!="Hot" and points>=75: reason+="; mandatory Hot gates not satisfied"
    if risk: reason+=f"; safety override: {risk}"
    if degraded: reason+="; provider failed, fallback requires review"
    return Assessment(grade=grade,points=points,confidence=confidence,reason=reason,signals=signals,missing=missing)
