# Submission checklist (December 18, 2026 EOD per email)

- [x] Two simulated sources and runnable lead automation
- [x] CRM schema, identity, history and status transitions
- [x] Versioned LLM prompts with schema (live provider adapter implemented)
- [x] Deterministic scoring rubric, safety checks and action simulation
- [x] 50 labelled synthetic events, repeatable metrics, baseline comparison
- [x] Supplemental 12-case challenge evaluation and failure analysis
- [x] Mini PRD, reflection, AI assistance disclosure, diagram and demo script
- [x] Automated tests run in local environment
- [ ] Configure and verify a live LLM (Groq if available on your account, or local Ollama)
- [ ] Execute actual two-prompt comparison and commit resulting report/JSON. Review failures, cost and fallback count.
- [ ] Verify workflow on your machine and review all code; update reflection based on your experience.
- [ ] Create public GitHub repo, commit project and live results. Verify no .env, secrets, real customer information or local database.
- [ ] Record and upload 3–5 minute actual walkthrough of Hot, Warm, Cold, adversarial.
- [ ] Open public GitHub and video links signed out to confirm access.
- [ ] Submit both links to employer's Microsoft form from original email before deadline.

## Interview preparation
- Why not let model decide score? Consistent business policy; model cannot send arbitrary output.
- How dedup works? Exact normalized identity keys and unique source:event IDs; no fuzzy merging; conflicting identities go to humans.
- Why SQLite? Accepted lightweight CRM; tradeoff is serialized writer. Production use Postgres unique keys + workers.
- Failure semantics? Bounded retry/repair, conservative fallback with human escalation, dead-letter replay; delivery stable IDs and consent checks.
- Hot recall? Strong need + budget + urgency gates, missing fields clarify, no-contact Hot human handover. Challenge recall clearly shows current limitations.
- Are bookings real? No. Slot preferences persisted and confirmed in simulation; actual scheduling requires verified calendar integration.
- Why score confidence? Completeness rather than model self-confidence; not probability, needs calibration.
- How would you handle GDPR/privacy? First obtain consent/proper data policy, secure data, retention and deletion, provider agreement, review access; synthetic data in this demo.
- What was AI-assisted? Design/code/doc/test generation assisted by ChatGPT; discuss actual validation and changes honestly.
