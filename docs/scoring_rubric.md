# Lead scoring rubric (one page)

**Objective:** Prioritize qualified requests for a small technology-services business while protecting sales capacity and consent. Signals measure expressed intent, not personal attributes. Extractors produce facts; deterministic code awards points.

| Signal | Weight | Points and interpretation |
|---|---:|---|
| Need | 30 | 30 concrete tech project; 15 genuine general interest; 0 unknown/out of scope |
| Budget | 25 | 25 explicit amount or approved funds; 10 possible/flexible; 0 none/unknown |
| Timeline | 20 | 20 explicit urgent or approximately 30 days; 10 planned/no rush; 0 unknown |
| Authority | 15 | 15 explicit decision maker/owner; 0 non-buyer or unknown |
| Reachable contact | 10 | 10 valid normalized email/phone or Instagram handle; 0 unavailable |

- **Hot**: ≥75 points AND defined need, confirmed budget and urgent timeline. Offer a consultation (simulated) if reachable and safe. Authority can be unknown or non-decision maker if other strong signals are present; this favors Hot recall.
- **Warm**: ≥40 points but not eligible for Hot; 40–74 normally. Clarify up to two missing critical facts once, otherwise personalized template follow-up.
- **Cold**: below 40, or explicit out-of-scope. Park; if genuine interest and sufficient confidence, ask missing questions once.
- **Confidence**: min(0.98, 0.42 + 0.13 × number of known critical fields incl. contact), out-of-scope at least .92, degraded or risk max .45. This is a completeness heuristic, not calibrated probability. Below 0.60, no reachable contact, or any degraded provider -> human review regardless of grade.
- Safety is evaluated before extraction. Opt-out cancels pending sends and suppresses future sends. Injection, complaint/legal/abuse/person request and conflicting identities go to a human. Safety-only leads receive Cold to avoid fake commercial scoring. No label alone grants permission.
- **Message cap:** three reserved automated messages per lead lifetime; max one clarification containing at most two questions. No answer after 48h -> park retaining conservative score. Owner is human-queue on handover.

Examples: founder + CRM + approved budget + ASAP + contact = 100/Hot; website + flexible budget + next quarter + needs approval + contact = 60/Warm; student/no funds + contact = 10/Cold. Confirmed budget and concrete need with planned timing can score 90 yet remain Warm because urgency gate is not met.

Why these weights: project fit and financial readiness dominate (55%), urgency drives immediate outreach, authority reduces sales cycles, and contact enables routing. Validate weights/thresholds on a real consented holdout with human-labelled conversion outcomes before rollout; track Hot recall, false Hot bookings and sales capacity.
