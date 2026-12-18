"""Read-only CRM reporting. Count a person once and a stored event once."""
import json
from collections import Counter
from statistics import median


def overview(crm):
    leads = crm.rows("SELECT id,source,score FROM leads")
    enrolled = {row["id"] for row in leads}
    qualified, booked = set(), {}
    latency = []
    input_tokens = output_tokens = fallbacks = 0
    for row in crm.rows("SELECT lead_id,result,created_at FROM events ORDER BY created_at"):
        lead = row["lead_id"]
        if lead not in enrolled:
            continue
        result = json.loads(row["result"])
        if result["score"] in ("Hot", "Warm") and result["action"] in (
            "booking_invite", "warm_followup", "clarification", "delivery_failed"
        ):
            qualified.add(lead)
        if lead in qualified and result["status"] == "Booked":
            booked.setdefault(lead, row["created_at"])
        if result["provider"] == "offline" or result["model"] == "not-called":
            continue
        latency.append(result["latency_ms"])
        input_tokens += result["input_tokens"]
        output_tokens += result["output_tokens"]
        fallbacks += int(result["degraded"])

    latest = {}
    for row in crm.rows("SELECT lead_id,outcome,created_at FROM feedback ORDER BY created_at"):
        latest[row["lead_id"]] = row
    converted = {lead for lead, feedback in latest.items() if feedback["outcome"] == "converted"} & enrolled
    sources = Counter(row["source"] for row in leads)
    grades = Counter(row["score"] or "Unscored" for row in leads)
    return {
        "grades": dict(grades),
        "sources": dict(sources),
        "funnel": {"enquiries":len(leads), "qualified":len(qualified),
                   "booked":len(booked), "converted":sum(latest[lead]["created_at"] >= booked[lead] for lead in converted & booked.keys())},
        "all_conversions": len(converted),
        "ai": {"events":len(latency), "median_ms":median(latency) if latency else None,
               "input_tokens":input_tokens, "output_tokens":output_tokens, "fallbacks":fallbacks},
    }
