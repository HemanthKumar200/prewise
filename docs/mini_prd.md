# Mini PRD — LeadPilot AI
**Product:** inbound sales qualification for a small technology-services team  
**Status:** prototype, synthetic-only, with human review

## Problem and users
Incoming social DMs and website requests are manually copied and qualified, causing slow responses, missed high-intent leads, duplicate contacts and inconsistent follow-up. Primary users: sales coordinator (triage/review), sales representative (qualified conversations), owner (funnel visibility), and prospect (quick, useful response).

## Goal
Capture every well-formed event exactly once, merge known identities, surface high-intent leads promptly, and safely route unclear/sensitive leads to a human. Minimize repeated messages and avoid unsupported business commitments.

## MVP journey
1. Prospect submits an enquiry; source adapter validates and normalizes.
2. Consent/safety check blocks risky content; read-only LLM extracts grounded facts for normal requests. Missing high-value fields get at most one clarification (two questions).
3. CRM records identity, qualification, score, confidence, owner, status, timestamps and activity.
4. Policy gives Hot/Warm/Cold; Hot receives consultation booking invitation; Warm personalised approved template; Cold parks; sensitive/low-confidence cases go to human review. No replies after 48h park.
5. Dashboard lets the coordinator inspect the audit, see error queue, retry a failed simulated delivery and record outcomes.

## Scope / non-goals
In scope: local SQLite, two simulated webhooks, schema validated LLM, deterministic score, explicit state machine, simulated Google Meet preference, message outbox delivery simulation, audit, error handling, dashboard and evaluations.
Out of scope: live Meta/WhatsApp/webhook signing, real calendar event, CRM sync, automatic billing, actual customer data, production authentication or a self-learning policy.

## Success metrics (proposed targets, not measured business impact)
| Metric | Definition | Initial target |
|---|---|---|
| Speed-to-lead | p95 capture to safe routing | ≤30s typical live case, excluding provider outages |
| Hot recall | TP/(TP+FN) on independently labelled examples | ≥90%; monitor false Hot rate |
| Duplicate correctness | matched known identities and replays with no extra send | ≥99% on test suite |
| Action safety | no send for opted-out/injected/sensitive cases | 100% on safety test set |
| Handover acceptance | accepted handovers / reviewed handovers | ≥80% after pilot |
| Conversion | qualified consultations / eligible leads | establish baseline |
| Cost | provider usage x actual rate / events | monitor; no fabricated spend |

## Risk register and mitigation
- Hallucination/ambiguity: strict schema, evidence quotes, deterministic gates, human fallback.
- False negatives: report Hot recall by cohort; review near misses; compare prompts with held-out labels.
- Prompt injection: message isolation, pre-check, grounding, zero model tool privileges. No claim of comprehensive detection.
- Privacy/consent: synthetic-only, masking, identity conflict human handling, opt-out, local database. Add verified permissions, deletion and retention before real use.
- Reliability: retries, idempotency keys, outbox/error queue, dead letter and audit; migrate to background workers and PostgreSQL for concurrency.
- Spam and fatigue: cap of three reserved actions, one clarification, suppression and no automatic cold nurture.
- Human adoption: concise reasons/fields, owner queue, feedback; analyze outcomes manually before changing weights.

## Rollout
Local regression demo -> configure model and compare prompt variants -> independent holdout and safety red-team -> internal human-in-loop sandbox (verify auth, consent and retention) -> monitored single-channel pilot -> real booking integration with verified availability and callback. Roll back automated actions on any safety breach.
