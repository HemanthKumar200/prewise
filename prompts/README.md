# Versioned prompt pack

- qualification_v1.txt: basic role, schema, quote evidence, no actions.
- qualification_v2.txt: expanded field ontology, negation examples, multilingual/typo cues and explicit trust boundary.
- qualification.schema.json: JSON Schema generated from app.schemas.Qualification. Pydantic enforces types/enums and disallows additional fields.
- The request sends the schema in the system message and lead data in a JSON user message. JSON mode is requested. After malformed JSON/schema/network failures, the next request receives a short repair instruction. Three attempts in total. No free-form action execution.
- The grounding layer verifies literal evidence and strong positive signals; explicit negative evidence overrides. Known taxonomy rules are intentionally conservative and may discard true but unfamiliar paraphrases. Audit records actual model, prompt version, repaired/failure states, masked raw successful output and grounded fields; invalid output stores failure type rather than untrusted raw content.
- Offline rules v1/v2 are independent deterministic baselines that mirror some design choices, **not** prompt inference results. Live harness compares the actual prompts when a configured model is available.
- Follow-up messages are static approved templates in workflow.py: no generative action prompt or unapproved pricing.
