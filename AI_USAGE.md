# AI usage

> Draft. Edit it to reflect your own experience.

- **Tools:** Claude Code (Claude Opus) for scaffolding, code, tests and docs drafts.
- **Useful suggestion:** make the tools return plain dicts and have the workflow re-parse them with the
  same validator as the file loader. That one decision gave "validate tool responses", retries on a
  malformed response, and cross-tenant rejection without any extra code paths.
- **Suggestion corrected:** an early idea was to let a mock LLM produce the explanation directly from
  the notes and events. I replaced it with deterministic templates plus `guard_explanation`, so a
  compromised model's wording is rejected and the deterministic text is used instead (see
  `test_compromised_model_wording_is_rejected`).
